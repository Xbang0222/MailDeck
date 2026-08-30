from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

from outlook_web.db import get_db
from outlook_web.repositories import accounts as accounts_repo

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_UNSET = object()


class AccountImportPayloadError(ValueError):
    """请求级导入参数错误；与单条账号校验失败区分。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AccountImportStorageError(RuntimeError):
    """批量导入提交事务失败。"""


@dataclass(frozen=True)
class MicrosoftImportCandidate:
    index: int
    line: int
    email: str = ""
    password: str = ""
    client_id: str = ""
    refresh_token: str = ""
    error: str = ""


def _normalize_string(
    value: Any,
    *,
    label: str,
    required: bool = False,
    max_length: Optional[int] = None,
) -> str:
    if value is None:
        text = ""
    elif isinstance(value, str):
        text = value.strip()
    else:
        raise ValueError(f"{label} 必须是字符串")

    if required and not text:
        raise ValueError(f"{label}不能为空")
    if any(not ch.isprintable() for ch in text):
        raise ValueError(f"{label}不能包含控制字符")
    if max_length is not None and len(text) > max_length:
        raise ValueError(f"{label}长度不能超过 {max_length} 个字符")
    return text


def _candidate_from_mapping(raw: Any, *, index: int, line: int) -> MicrosoftImportCandidate:
    if not isinstance(raw, Mapping):
        return MicrosoftImportCandidate(index=index, line=line, error="账号条目必须是对象")

    email = ""
    try:
        email = _normalize_string(raw.get("email"), label="邮箱", required=True, max_length=320).lower()
        if not _EMAIL_RE.match(email):
            raise ValueError("邮箱格式不正确")
        password = _normalize_string(raw.get("password"), label="密码", max_length=500)
        client_id = _normalize_string(raw.get("client_id"), label="Client ID", required=True, max_length=200)
        # Refresh Token 可能很长，也可能合法包含 `----`。
        # 这里只去除首尾空白，绝不按分隔符或固定长度截断。
        refresh_token = _normalize_string(raw.get("refresh_token"), label="Refresh Token", required=True)
    except ValueError as exc:
        return MicrosoftImportCandidate(index=index, line=line, email=email, error=str(exc))

    return MicrosoftImportCandidate(
        index=index,
        line=line,
        email=email,
        password=password,
        client_id=client_id,
        refresh_token=refresh_token,
    )


def _structured_candidates(accounts: Any) -> tuple[list[MicrosoftImportCandidate], int]:
    if not isinstance(accounts, list):
        raise AccountImportPayloadError("ACCOUNT_IMPORT_ACCOUNTS_INVALID", "accounts 必须是数组")
    if not accounts:
        raise AccountImportPayloadError("ACCOUNT_IMPORT_INPUT_REQUIRED", "请至少提供一个账号")

    candidates = [_candidate_from_mapping(raw, index=index, line=index) for index, raw in enumerate(accounts, start=1)]
    return candidates, len(accounts)


def _legacy_candidates(account_string: Any) -> tuple[list[MicrosoftImportCandidate], int]:
    if not isinstance(account_string, str):
        raise AccountImportPayloadError("ACCOUNT_IMPORT_TEXT_INVALID", "account_string 必须是字符串")
    if not account_string.strip():
        raise AccountImportPayloadError("ACCOUNT_IMPORT_INPUT_REQUIRED", "请输入账号信息")

    raw_lines = account_string.splitlines()
    candidates: list[MicrosoftImportCandidate] = []
    candidate_index = 0
    for line_number, raw_line in enumerate(raw_lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        candidate_index += 1
        # 最多切三次，确保 refresh_token 中的后续 `----` 原样保留。
        parts = line.split("----", 3)
        if len(parts) != 4:
            email = parts[0].strip().lower() if parts else ""
            candidates.append(
                MicrosoftImportCandidate(
                    index=candidate_index,
                    line=line_number,
                    email=email,
                    error="格式错误，应为：邮箱----密码----client_id----refresh_token",
                )
            )
            continue

        candidates.append(
            _candidate_from_mapping(
                {
                    "email": parts[0],
                    "password": parts[1],
                    "client_id": parts[2],
                    "refresh_token": parts[3],
                },
                index=candidate_index,
                line=line_number,
            )
        )

    if not candidates:
        raise AccountImportPayloadError("ACCOUNT_IMPORT_INPUT_REQUIRED", "请输入账号信息")
    return candidates, len(raw_lines)


def _normalize_duplicate_strategy(value: Any) -> str:
    strategy = str(value or "skip").strip().lower()
    if strategy not in {"skip", "overwrite"}:
        raise AccountImportPayloadError(
            "ACCOUNT_IMPORT_DUPLICATE_STRATEGY_INVALID",
            "duplicate_strategy 仅支持 skip 或 overwrite",
        )
    return strategy


def _failed_result(candidate: MicrosoftImportCandidate, error: str) -> dict[str, Any]:
    return {
        "index": candidate.index,
        "line": candidate.line,
        "email": candidate.email,
        "status": "failed",
        "error": error,
    }


def _public_result(candidate: MicrosoftImportCandidate, status: str) -> dict[str, Any]:
    return {
        "index": candidate.index,
        "line": candidate.line,
        "email": candidate.email,
        "status": status,
    }


def _errors_from_results(results: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "index": int(item.get("index") or 0),
            "line": int(item.get("line") or item.get("index") or 0),
            "email": str(item.get("email") or ""),
            "error": str(item.get("error") or "导入失败"),
        }
        for item in results
        if item.get("status") == "failed"
    ]


def _import_candidate(
    candidate: MicrosoftImportCandidate,
    *,
    group_id: int,
    strategy: str,
    connection: sqlite3.Connection,
) -> tuple[str, dict[str, Any]]:
    """导入一条已解析账号，并返回统计状态与公开结果。"""
    if candidate.error:
        return "failed", _failed_result(candidate, candidate.error)

    existing = accounts_repo.find_account_identity_by_email(
        candidate.email,
        db=connection,
        case_insensitive=True,
    )
    if existing is not None:
        if strategy == "skip":
            return "skipped", _public_result(candidate, "skipped")

        existing_type = str(existing.get("account_type") or "outlook").strip().lower()
        existing_provider = str(existing.get("provider") or "outlook").strip().lower()
        if existing_type != "outlook" or existing_provider not in {"outlook", "microsoft"}:
            return "failed", _failed_result(candidate, "同邮箱已存在非 Microsoft 账号，不能覆盖")

        updated = accounts_repo.update_account_credentials(
            int(existing["id"]),
            db=connection,
            commit=False,
            password=candidate.password,
            client_id=candidate.client_id,
            refresh_token=candidate.refresh_token,
            account_type="outlook",
            provider="outlook",
            imap_host="",
            imap_port=993,
            imap_password="",
            group_id=group_id,
        )
        if updated:
            return "overwritten", _public_result(candidate, "overwritten")
        return "failed", _failed_result(candidate, "覆盖账号失败")

    inserted = accounts_repo.add_account(
        candidate.email,
        candidate.password,
        candidate.client_id,
        candidate.refresh_token,
        group_id=group_id,
        account_type="outlook",
        provider="outlook",
        db=connection,
        commit=False,
    )
    if inserted:
        return "imported", _public_result(candidate, "imported")
    return "failed", _failed_result(candidate, "写入账号失败")


def import_microsoft_accounts(
    *,
    group_id: int,
    accounts: Any = _UNSET,
    account_string: Any = None,
    duplicate_strategy: Any = "skip",
    db: Optional[sqlite3.Connection] = None,
) -> dict[str, Any]:
    """导入 Microsoft OAuth 账号。

    `accounts` 存在时使用结构化模式；否则兼容旧 `account_string` 文本模式。
    所有有效写入在一个事务中提交，单条校验失败不会阻断其他条目。
    """

    strategy = _normalize_duplicate_strategy(duplicate_strategy)
    if accounts is not _UNSET:
        mode = "structured"
        candidates, total_lines = _structured_candidates(accounts)
    else:
        mode = "text"
        candidates, total_lines = _legacy_candidates(account_string)

    connection = db or get_db()
    counts = {"imported": 0, "overwritten": 0, "skipped": 0, "failed": 0}
    results: list[dict[str, Any]] = []

    try:
        for candidate in candidates:
            status, result = _import_candidate(
                candidate,
                group_id=group_id,
                strategy=strategy,
                connection=connection,
            )
            counts[status] += 1
            results.append(result)

        connection.commit()
    except Exception as exc:
        try:
            connection.rollback()
        except Exception:
            pass
        raise AccountImportStorageError("数据库写入失败，请重试") from exc

    errors = _errors_from_results(results)
    summary = {
        "mode": mode,
        "group_id": int(group_id),
        "total": len(candidates),
        "total_lines": total_lines,
        "imported": counts["imported"],
        "overwritten": counts["overwritten"],
        "skipped": counts["skipped"],
        "failed": counts["failed"],
        "duplicate_strategy": strategy,
        "errors_total": len(errors),
        "errors_returned": len(errors),
        "errors_truncated": False,
    }
    return {"summary": summary, "results": results, "errors": errors}
