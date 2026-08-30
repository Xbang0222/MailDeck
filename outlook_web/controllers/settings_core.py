from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from flask import current_app, jsonify, request

from outlook_web import config
from outlook_web.audit import log_audit
from outlook_web.db import get_db
from outlook_web.errors import build_error_response
from outlook_web.repositories import settings as settings_repo
from outlook_web.security.auth import login_required
from outlook_web.security.crypto import encrypt_data, hash_password
from outlook_web.services import email_push, webhook_push

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_BOOL_FIELDS = {
    "enable_auto_polling",
    "enable_scheduled_refresh",
    "use_cron_schedule",
    "email_notification_enabled",
    "webhook_notification_enabled",
}
_INT_FIELDS = {
    "polling_interval": (3, 300),
    "polling_count": (0, 100),
    "refresh_interval_days": (1, 365),
    "refresh_delay_seconds": (0, 300),
    "telegram_poll_interval": (10, 86400),
}
_TEXT_FIELDS = {
    "refresh_cron",
    "email_notification_recipient",
    "telegram_bot_token",
    "telegram_chat_id",
    "telegram_proxy_url",
    "webhook_notification_url",
    "webhook_notification_token",
    "login_password",
}
_SUPPORTED_FIELDS = _BOOL_FIELDS | set(_INT_FIELDS) | _TEXT_FIELDS
_SCHEDULER_FIELDS = {
    "enable_scheduled_refresh",
    "use_cron_schedule",
    "refresh_cron",
    "refresh_interval_days",
    "refresh_delay_seconds",
    "email_notification_enabled",
    "email_notification_recipient",
    "telegram_poll_interval",
}


def _error(
    code: str,
    message: str,
    *,
    status: int = 400,
    message_en: str | None = None,
    details: Any = None,
):
    return build_error_response(
        code,
        message,
        message_en=message_en,
        status=status,
        details=details,
    )


def _parse_bool(value: Any, *, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    normalized = str(value or "").strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off"}:
        return False
    raise ValueError(f"{field} 必须是布尔值")


def _parse_int(value: Any, *, field: str, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} 必须是整数") from exc
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{field} 必须在 {minimum}-{maximum} 之间")
    return parsed


def _validate_cron_expression(value: Any) -> str:
    expression = str(value or "").strip()
    if not expression:
        raise ValueError("Cron 表达式不能为空")
    if len(expression.split()) != 5:
        raise ValueError("Cron 表达式必须是 5 段")
    try:
        from croniter import croniter

        croniter(expression, datetime.now())
    except Exception as exc:
        raise ValueError("Cron 表达式无效") from exc
    return expression


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}{'*' * (len(value) - 8)}{value[-4:]}"


def _setting_bool(all_settings: dict[str, str], key: str, default: bool = False) -> bool:
    fallback = "true" if default else "false"
    return str(all_settings.get(key, fallback)).strip().lower() == "true"


def _stored_int(
    all_settings: dict[str, str],
    key: str,
    default: int,
    *,
    minimum: int,
    maximum: int,
) -> int:
    try:
        value = int(all_settings.get(key, str(default)) or default)
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


@login_required
def api_get_settings() -> Any:
    all_settings = settings_repo.get_all_settings()
    telegram_token = settings_repo.get_telegram_bot_token()
    safe_settings = {
        "enable_auto_polling": _setting_bool(all_settings, "enable_auto_polling"),
        "polling_interval": _stored_int(
            all_settings,
            "polling_interval",
            10,
            minimum=3,
            maximum=300,
        ),
        "polling_count": _stored_int(
            all_settings,
            "polling_count",
            5,
            minimum=0,
            maximum=100,
        ),
        "enable_scheduled_refresh": _setting_bool(
            all_settings,
            "enable_scheduled_refresh",
            default=True,
        ),
        "use_cron_schedule": _setting_bool(all_settings, "use_cron_schedule"),
        "refresh_cron": all_settings.get("refresh_cron", "0 2 * * *"),
        "refresh_interval_days": _stored_int(
            all_settings,
            "refresh_interval_days",
            30,
            minimum=1,
            maximum=365,
        ),
        "refresh_delay_seconds": _stored_int(
            all_settings,
            "refresh_delay_seconds",
            5,
            minimum=0,
            maximum=300,
        ),
        "email_notification_enabled": _setting_bool(
            all_settings,
            "email_notification_enabled",
        ),
        "email_notification_recipient": all_settings.get(
            "email_notification_recipient",
            "",
        ),
        "telegram_bot_token": _mask_secret(telegram_token),
        "telegram_chat_id": all_settings.get("telegram_chat_id", ""),
        "telegram_poll_interval": _stored_int(
            all_settings,
            "telegram_poll_interval",
            600,
            minimum=10,
            maximum=86400,
        ),
        "telegram_proxy_url": settings_repo.get_telegram_proxy_url(),
        "webhook_notification_enabled": settings_repo.get_webhook_notification_enabled(),
        "webhook_notification_url": settings_repo.get_webhook_notification_url(),
        "webhook_notification_token": settings_repo.get_webhook_notification_token_masked(),
        "login_password_set": bool(settings_repo.get_login_password()),
        "allow_login_password_change": config.get_allow_login_password_change(),
    }
    return jsonify({"success": True, "settings": safe_settings})


def _normalize_update(data: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    unsupported = sorted(set(data) - _SUPPORTED_FIELDS)
    if unsupported:
        raise ValueError(f"不支持的设置字段：{', '.join(unsupported)}")
    if not data:
        raise ValueError("没有需要更新的设置")

    normalized: dict[str, str] = {}
    labels: list[str] = []
    for field in _BOOL_FIELDS & data.keys():
        normalized[field] = "true" if _parse_bool(data[field], field=field) else "false"
        labels.append(field)
    for field, (minimum, maximum) in _INT_FIELDS.items():
        if field not in data:
            continue
        normalized[field] = str(
            _parse_int(
                data[field],
                field=field,
                minimum=minimum,
                maximum=maximum,
            )
        )
        labels.append(field)

    for field in _TEXT_FIELDS & data.keys():
        value = data[field]
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{field} 必须是字符串")
        normalized[field] = str(value or "").strip()
        labels.append(field)

    cron_enabled = (
        normalized.get(
            "use_cron_schedule",
            settings_repo.get_setting("use_cron_schedule", "false"),
        )
        == "true"
    )
    scheduled_enabled = (
        normalized.get(
            "enable_scheduled_refresh",
            settings_repo.get_setting("enable_scheduled_refresh", "true"),
        )
        == "true"
    )
    if "refresh_cron" in normalized:
        normalized["refresh_cron"] = _validate_cron_expression(normalized["refresh_cron"])
    elif cron_enabled and scheduled_enabled:
        _validate_cron_expression(settings_repo.get_setting("refresh_cron", "0 2 * * *"))

    email_enabled = (
        normalized.get(
            "email_notification_enabled",
            settings_repo.get_setting("email_notification_enabled", "false"),
        )
        == "true"
    )
    email_recipient = normalized.get(
        "email_notification_recipient",
        settings_repo.get_setting("email_notification_recipient", ""),
    )
    if email_recipient and not _EMAIL_RE.match(email_recipient):
        raise ValueError("接收通知邮箱格式无效")
    if email_enabled:
        if not email_recipient:
            raise ValueError("启用邮件通知时必须填写接收邮箱")
        email_push.get_email_push_service_config()

    webhook_enabled = (
        normalized.get(
            "webhook_notification_enabled",
            settings_repo.get_setting("webhook_notification_enabled", "false"),
        )
        == "true"
    )
    webhook_url = normalized.get(
        "webhook_notification_url",
        settings_repo.get_webhook_notification_url(),
    )
    if webhook_enabled or webhook_url:
        webhook_push.validate_webhook_url(webhook_url)

    if "login_password" in normalized:
        password = normalized.pop("login_password")
        if password:
            if not config.get_allow_login_password_change():
                raise PermissionError("当前站点已禁用登录密码修改")
            if len(password) < 8:
                raise ValueError("登录密码至少 8 位")
            normalized["login_password"] = hash_password(password)
        else:
            labels.remove("login_password")

    if "telegram_bot_token" in normalized:
        token = normalized["telegram_bot_token"]
        current_mask = _mask_secret(settings_repo.get_telegram_bot_token())
        if token and token == current_mask:
            normalized.pop("telegram_bot_token")
            labels.remove("telegram_bot_token")
        elif token:
            normalized["telegram_bot_token"] = encrypt_data(token)

    if "webhook_notification_token" in normalized:
        token = normalized["webhook_notification_token"]
        current_mask = settings_repo.get_webhook_notification_token_masked()
        if token and token == current_mask:
            normalized.pop("webhook_notification_token")
            labels.remove("webhook_notification_token")
        elif token:
            normalized["webhook_notification_token"] = encrypt_data(token)

    return normalized, labels


@login_required
def api_update_settings() -> Any:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error(
            "SETTINGS_PAYLOAD_INVALID",
            "请求体必须是 JSON 对象",
            message_en="Request body must be a JSON object",
        )

    try:
        normalized, labels = _normalize_update(data)
    except PermissionError as exc:
        return _error(
            "LOGIN_PASSWORD_CHANGE_DISABLED",
            str(exc),
            status=403,
            message_en="Login password changes are disabled on this site",
        )
    except email_push.EmailPushError as exc:
        return _error(
            exc.code,
            exc.message,
            status=exc.status,
            message_en=exc.message_en,
            details=exc.details,
        )
    except webhook_push.WebhookPushError as exc:
        return _error(
            exc.code,
            exc.message,
            status=exc.status,
            message_en=exc.message_en,
            details=exc.details,
        )
    except ValueError as exc:
        return _error(
            "SETTINGS_VALIDATION_FAILED",
            str(exc),
            message_en="Settings validation failed",
        )

    if not normalized:
        return jsonify({"success": True, "message": "设置未发生变化"})

    db = get_db()
    try:
        db.executemany(
            """
            INSERT OR REPLACE INTO settings (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            """,
            list(normalized.items()),
        )
        db.commit()
    except Exception:
        db.rollback()
        return _error(
            "SETTINGS_SAVE_FAILED",
            "设置保存失败，请重试",
            status=500,
            message_en="Failed to save settings",
        )

    scheduler_reloaded: bool | None = None
    if set(normalized) & _SCHEDULER_FIELDS:
        try:
            from outlook_web.services import graph as graph_service
            from outlook_web.services import scheduler as scheduler_service

            scheduler = scheduler_service.get_scheduler_instance()
            if scheduler is not None:
                scheduler_service.configure_scheduler_jobs(
                    scheduler,
                    current_app._get_current_object(),
                    graph_service.test_refresh_token_with_rotation,
                )
                scheduler_reloaded = True
            else:
                scheduler_reloaded = False
        except Exception:
            scheduler_reloaded = False

    log_audit(
        "update",
        "settings",
        None,
        json.dumps(
            {
                "updated": labels,
                "scheduler_reloaded": scheduler_reloaded,
            },
            ensure_ascii=False,
        ),
    )
    return jsonify(
        {
            "success": True,
            "message": "设置已保存",
            "scheduler_reloaded": scheduler_reloaded,
        }
    )


@login_required
def api_validate_cron() -> Any:
    data = request.get_json(silent=True) or {}
    try:
        expression = _validate_cron_expression(data.get("cron_expression"))
    except ValueError as exc:
        return _error(
            "CRON_EXPRESSION_INVALID",
            str(exc),
            message_en="Invalid cron expression",
        )
    return jsonify(
        {
            "success": True,
            "message": "Cron 表达式有效",
            "cron_expression": expression,
        }
    )


@login_required
def api_test_email() -> Any:
    try:
        recipient = email_push.send_test_email()
    except email_push.EmailPushError as exc:
        return _error(
            exc.code,
            exc.message,
            status=exc.status,
            message_en=exc.message_en,
            details=exc.details,
        )
    log_audit("email_notification_test", "settings", None, f"recipient={recipient}")
    return jsonify({"success": True, "message": "测试邮件已发送"})


@login_required
def api_test_telegram() -> Any:
    from outlook_web.services.telegram_push import _send_telegram_message

    token = settings_repo.get_telegram_bot_token()
    chat_id = settings_repo.get_setting("telegram_chat_id", "").strip()
    if not token or not chat_id:
        return _error(
            "TELEGRAM_NOT_CONFIGURED",
            "请先配置 Telegram Bot Token 和 Chat ID",
            message_en="Please configure Telegram Bot Token and Chat ID first",
        )
    if not _send_telegram_message(token, chat_id, "✅ MailDeck 测试消息：配置正确"):
        return _error(
            "TELEGRAM_TEST_SEND_FAILED",
            "发送失败，请检查 Bot Token 和 Chat ID",
            status=502,
            message_en="Failed to send Telegram test message",
        )
    log_audit("telegram_test", "settings", None, "测试消息发送成功")
    return jsonify({"success": True, "message": "Telegram 测试消息已发送"})


@login_required
def api_test_webhook() -> Any:
    try:
        result = webhook_push.send_test_webhook_message()
    except webhook_push.WebhookPushError as exc:
        return _error(
            exc.code,
            exc.message,
            status=exc.status,
            message_en=exc.message_en,
            details=exc.details,
        )
    log_audit(
        "webhook_notification_test",
        "settings",
        None,
        (f"success=true url={result.get('url') or ''} " f"status={result.get('status_code')}"),
    )
    return jsonify(
        {
            "success": True,
            "message": "Webhook 测试消息已发送",
            **{
                key: result.get(key)
                for key in ("url", "status_code", "duration_ms", "attempts")
                if result.get(key) is not None
            },
        }
    )
