from __future__ import annotations

import math
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List

from outlook_web.db import get_db


def _db(conn: sqlite3.Connection | None = None) -> sqlite3.Connection:
    return conn or get_db()


def _safe_div(numerator: int | float, denominator: int | float) -> float:
    if not denominator:
        return 0.0
    return float(numerator) / float(denominator)


def _percentile95(values: Iterable[int]) -> int:
    numbers = sorted(int(value or 0) for value in values)
    if not numbers:
        return 0
    index = max(0, math.ceil(len(numbers) * 0.95) - 1)
    return numbers[index]


def _channel_label(channel: str) -> str:
    return {
        "graph_inbox": "Graph Inbox",
        "graph_junk": "Graph Junk",
        "imap_new": "IMAP New",
        "imap_old": "IMAP Old",
        "temp_mail": "历史记录",
        "ai_fallback": "AI Fallback",
        "graph_delta": "Graph",
        "imap_ssl": "IMAP",
    }.get(str(channel or "").strip(), str(channel or "") or "unknown")


def _action_group(action: str) -> str:
    text = str(action or "").strip().lower()
    if text.startswith("external_") or "external" in text:
        return "external_api"
    if text in {"claim", "complete", "release", "expire", "read"} or "pool" in text:
        return "legacy"
    if "setting" in text or "config" in text:
        return "settings"
    if "account" in text or "group" in text or "tag" in text:
        return "account_change"
    return "other"


def get_overview_summary(conn: sqlite3.Connection | None = None) -> Dict[str, Any]:
    # 概览入口：聚合账号状态、刷新健康度和今日收件摘要。
    db = _db(conn)

    account_rows = db.execute("""
        SELECT COALESCE(status, '') AS status, COUNT(*) AS cnt
        FROM accounts
        GROUP BY COALESCE(status, '')
        """).fetchall()
    account_status = {
        "total": 0,
        "active": 0,
        "expired": 0,
        "pending_refresh": 0,
        "error": 0,
    }
    for row in account_rows:
        status = str(row["status"] or "").strip().lower()
        count = int(row["cnt"] or 0)
        account_status["total"] += count
        if status == "active":
            account_status["active"] += count
        elif status in {"expired", "inactive", "disabled"}:
            account_status["expired"] += count
        elif status in {"pending_refresh", "refresh_required"}:
            account_status["pending_refresh"] += count
        elif status in {"error", "failed"}:
            account_status["error"] += count

    refresh_last = db.execute("""
        SELECT started_at, finished_at, total, success_count, failed_count
        FROM refresh_runs
        ORDER BY started_at DESC, id DESC
        LIMIT 1
        """).fetchone()
    refresh_7d = db.execute("""
        SELECT COALESCE(SUM(success_count), 0) AS success_sum,
               COALESCE(SUM(total), 0) AS total_sum
        FROM refresh_runs
        WHERE datetime(started_at) >= datetime('now', '-7 day')
        """).fetchone()

    duration_seconds = 0
    if refresh_last and refresh_last["started_at"] and refresh_last["finished_at"]:
        duration_row = db.execute(
            """
            SELECT CAST((julianday(?) - julianday(?)) * 86400 AS INTEGER) AS duration_s
            """,
            (refresh_last["finished_at"], refresh_last["started_at"]),
        ).fetchone()
        duration_seconds = int(duration_row["duration_s"] or 0) if duration_row else 0

    today_start = int(datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    today_logs = db.execute(
        """
        SELECT COUNT(*) AS verification_count
        FROM verification_extract_logs
        WHERE started_at >= ?
        """,
        (today_start,),
    ).fetchone()
    today_messages = db.execute("""
        SELECT COUNT(*) AS message_count
        FROM accounts
        WHERE datetime(latest_email_received_at) >= datetime('now', 'start of day')
        """).fetchone()

    return {
        "account_status": account_status,
        "refresh_health": {
            "last_run_at": refresh_last["started_at"] if refresh_last else None,
            "last_success_count": int(refresh_last["success_count"] or 0) if refresh_last else 0,
            "last_fail_count": int(refresh_last["failed_count"] or 0) if refresh_last else 0,
            "last_duration_s": duration_seconds,
            "success_rate_7d": _safe_div(
                int(refresh_7d["success_sum"] or 0) if refresh_7d else 0,
                int(refresh_7d["total_sum"] or 0) if refresh_7d else 0,
            ),
        },
        "kpi": {
            "emails_received": int(today_messages["message_count"] or 0) if today_messages else 0,
            "verification_extracted": int(today_logs["verification_count"] or 0) if today_logs else 0,
        },
    }


def get_verification_stats(
    conn: sqlite3.Connection | None = None,
    *,
    days: int = 7,
    recent_limit: int = 10,
) -> Dict[str, Any]:
    # 验证码提取统计：汇总成功率、渠道分布、AI 增强效果、P95 延迟，支持运营洞察
    db = _db(conn)
    cutoff = time.time() - max(int(days), 1) * 86400

    rows = db.execute(
        """
        SELECT id, account_id, channel, started_at, finished_at, duration_ms, result_type,
               code_found, used_ai, error_code, trace_id
        FROM verification_extract_logs
        WHERE started_at >= ?
        ORDER BY started_at DESC, id DESC
        """,
        (cutoff,),
    ).fetchall()

    total_count = len(rows)
    success_count = sum(1 for row in rows if str(row["result_type"] or "") != "none")
    fail_count = total_count - success_count
    ai_rows = [row for row in rows if int(row["used_ai"] or 0) == 1]
    ai_success = sum(1 for row in ai_rows if str(row["result_type"] or "") != "none")
    durations = [int(row["duration_ms"] or 0) for row in rows]

    channel_stats_map: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        channel = str(row["channel"] or "") or "unknown"
        entry = channel_stats_map.setdefault(
            channel,
            {
                "channel": channel,
                "label": _channel_label(channel),
                "count": 0,
                "success_count": 0,
                "duration_total_ms": 0,
            },
        )
        entry["count"] += 1
        entry["duration_total_ms"] += int(row["duration_ms"] or 0)
        if str(row["result_type"] or "") != "none":
            entry["success_count"] += 1

    channel_stats = []
    for entry in channel_stats_map.values():
        count = int(entry["count"] or 0)
        success = int(entry["success_count"] or 0)
        duration_total = int(entry["duration_total_ms"] or 0)
        channel_stats.append(
            {
                "channel": entry["channel"],
                "label": entry["label"],
                "count": count,
                "success_count": success,
                "success_rate": _safe_div(success, count),
                "avg_duration_ms": int(duration_total / count) if count else 0,
            }
        )
    channel_stats.sort(key=lambda item: (-int(item["count"]), item["channel"]))

    # 负 account_id 是旧版本写入的历史邮箱记录；保留关联读取以兼容既有数据库。
    recent_rows = db.execute(
        """
        SELECT vel.id, vel.started_at, vel.channel, vel.code_found, vel.duration_ms,
               vel.result_type, vel.used_ai, vel.error_code,
               COALESCE(a.email, tm.email, '') AS account_email
        FROM verification_extract_logs AS vel
        LEFT JOIN accounts AS a ON vel.account_id > 0 AND a.id = vel.account_id
        LEFT JOIN temp_emails AS tm ON vel.account_id < 0 AND tm.id = -vel.account_id
        ORDER BY vel.started_at DESC, vel.id DESC
        LIMIT ?
        """,
        (max(int(recent_limit), 1),),
    ).fetchall()
    recent = [
        {
            "id": int(row["id"]),
            "started_at": float(row["started_at"] or 0),
            "account_email": row["account_email"] or "",
            "channel": row["channel"] or "",
            "channel_label": _channel_label(str(row["channel"] or "")),
            "code_found": row["code_found"],
            "duration_ms": int(row["duration_ms"] or 0),
            "result_type": row["result_type"] or "none",
            "used_ai": bool(row["used_ai"]),
            "error_code": row["error_code"],
        }
        for row in recent_rows
    ]

    return {
        "kpi": {
            "total_count": total_count,
            "success_count": success_count,
            "fail_count": fail_count,
            "daily_avg": int(total_count / max(int(days), 1)) if total_count else 0,
            "success_rate": _safe_div(success_count, total_count),
            "ai_used_count": len(ai_rows),
            "ai_success_rate": _safe_div(ai_success, len(ai_rows)),
            "avg_duration_ms": int(sum(durations) / len(durations)) if durations else 0,
            "p95_duration_ms": _percentile95(durations),
        },
        "channel_stats": channel_stats,
        "recent": recent,
    }


def get_external_api_stats(conn: sqlite3.Connection | None = None, *, days: int = 7) -> Dict[str, Any]:
    # 外部 API 消费者统计：按调用方维度聚合调用量、成功率、端点分布，用于 API 用量监控
    db = _db(conn)
    days = max(int(days), 1)
    today = date.today()
    day_list = [(today - timedelta(days=offset)).isoformat() for offset in range(days - 1, -1, -1)]
    day_set = set(day_list)

    rows = db.execute("""
        SELECT consumer_key,
               consumer_name,
               caller_id,
               COALESCE(NULLIF(usage_date, ''), NULLIF(date, ''), '') AS usage_day,
               endpoint,
               total_count,
               call_count,
               success_count,
               error_count,
               last_used_at
        FROM external_api_consumer_usage_daily
        """).fetchall()

    filtered = []
    for row in rows:
        usage_day = str(row["usage_day"] or "")
        if usage_day in day_set:
            total_value = int(row["call_count"] or 0) if int(row["call_count"] or 0) > 0 else int(row["total_count"] or 0)
            filtered.append(
                {
                    "consumer_key": row["consumer_key"] or "",
                    "consumer_name": row["consumer_name"] or "",
                    "caller_id": row["caller_id"] or "",
                    "usage_day": usage_day,
                    "endpoint": row["endpoint"] or "",
                    "total_count": total_value,
                    "success_count": int(row["success_count"] or 0),
                    "error_count": int(row["error_count"] or 0),
                    "last_used_at": row["last_used_at"] or "",
                }
            )

    daily_map = {day: 0 for day in day_list}
    endpoint_map: Dict[str, int] = {}
    caller_map: Dict[str, Dict[str, Any]] = {}
    week_calls = 0
    week_success = 0
    week_errors = 0
    today_calls = 0

    for row in filtered:
        count = int(row["total_count"] or 0)
        success_count = int(row["success_count"] or 0)
        error_count = int(row["error_count"] or 0)
        day = row["usage_day"]
        daily_map[day] = daily_map.get(day, 0) + count
        endpoint = row["endpoint"] or ""
        endpoint_map[endpoint] = endpoint_map.get(endpoint, 0) + count

        caller_key = row["consumer_key"] or row["caller_id"] or row["consumer_name"] or "unknown"
        caller = caller_map.setdefault(
            caller_key,
            {
                "caller_id": row["caller_id"] or caller_key,
                "consumer_key": row["consumer_key"] or caller_key,
                "display_name": row["consumer_name"] or row["caller_id"] or caller_key,
                "today_calls": 0,
                "week_calls": 0,
                "success_count": 0,
                "total_count": 0,
                "last_used_at": "",
            },
        )
        caller["week_calls"] += count
        caller["success_count"] += success_count
        caller["total_count"] += count
        if day == today.isoformat():
            caller["today_calls"] += count
            today_calls += count
        if row["last_used_at"] and str(row["last_used_at"]) > str(caller["last_used_at"]):
            caller["last_used_at"] = row["last_used_at"]

        week_calls += count
        week_success += success_count
        week_errors += error_count

    yesterday_calls = daily_map.get((today - timedelta(days=1)).isoformat(), 0)
    daily_series = [{"date": day, "count": daily_map.get(day, 0)} for day in day_list]
    caller_rank = [
        {
            "caller_id": item["caller_id"],
            "consumer_key": item["consumer_key"],
            "key_name": item["display_name"],
            "today_calls": item["today_calls"],
            "week_calls": item["week_calls"],
            "success_rate": _safe_div(item["success_count"], item["total_count"]),
            "last_used_at": item["last_used_at"],
        }
        for item in sorted(caller_map.values(), key=lambda value: (-value["week_calls"], value["display_name"]))
    ]

    total_endpoint_calls = sum(endpoint_map.values())
    by_endpoint = [
        {
            "endpoint": endpoint,
            "count": count,
            "rate": _safe_div(count, total_endpoint_calls),
        }
        for endpoint, count in sorted(endpoint_map.items(), key=lambda item: (-item[1], item[0]))
    ]

    return {
        "kpi": {
            "today_calls": today_calls,
            "week_calls": week_calls,
            "today_vs_yesterday_rate": _safe_div(today_calls - yesterday_calls, yesterday_calls) if yesterday_calls else 0.0,
            "success_rate": _safe_div(week_success, week_calls),
            "error_count": week_errors,
            "active_callers": sum(1 for item in caller_map.values() if item["week_calls"] > 0),
        },
        "daily_series": daily_series,
        "by_endpoint": by_endpoint,
        "caller_rank": caller_rank,
    }


def get_activity_stats(
    conn: sqlite3.Connection | None = None,
    *,
    hours: int = 24,
    timeline_limit: int = 20,
) -> Dict[str, Any]:
    # 活动时间线：合并审计日志 + 通知推送 + 验证码提取三种事件源，按时间倒序统一展示
    db = _db(conn)
    hours = max(int(hours), 1)
    audit_rows = db.execute(
        """
        SELECT action, resource_type, operator, status, created_at
        FROM audit_logs
        WHERE datetime(created_at) >= datetime('now', ?)
        ORDER BY created_at DESC, id DESC
        """,
        (f"-{hours} hour",),
    ).fetchall()
    notification_rows = db.execute(
        """
        SELECT channel, status, created_at, delivered_at
        FROM notification_delivery_logs
        WHERE datetime(created_at) >= datetime('now', ?)
        ORDER BY created_at DESC, id DESC
        """,
        (f"-{hours} hour",),
    ).fetchall()
    verification_cutoff = time.time() - hours * 3600
    verification_rows = db.execute(
        """
        SELECT started_at, channel, result_type, code_found, duration_ms
        FROM verification_extract_logs
        WHERE started_at >= ?
        ORDER BY started_at DESC, id DESC
        """,
        (verification_cutoff,),
    ).fetchall()

    op_type_map: Dict[str, int] = {}
    for row in audit_rows:
        key = _action_group(str(row["action"] or ""))
        op_type_map[key] = op_type_map.get(key, 0) + 1

    notification_stats: Dict[str, Dict[str, Any]] = {}
    for row in notification_rows:
        channel = str(row["channel"] or "").strip() or "unknown"
        item = notification_stats.setdefault(channel, {"count": 0, "success_count": 0, "success_rate": 0.0})
        item["count"] += 1
        if str(row["status"] or "").strip().lower() == "sent":
            item["success_count"] += 1
    for item in notification_stats.values():
        item["success_rate"] = _safe_div(item["success_count"], item["count"])

    timeline: List[Dict[str, Any]] = []
    for row in audit_rows:
        timeline.append(
            {
                "time": row["created_at"] or "",
                "action": row["action"] or "",
                "status": row["status"] or "ok",
                "resource_type": row["resource_type"] or "",
                "operator": row["operator"] or "",
            }
        )
    for row in notification_rows:
        timeline.append(
            {
                "time": row["delivered_at"] or row["created_at"] or "",
                "action": f"notification:{row['channel'] or 'unknown'}",
                "status": row["status"] or "",
            }
        )
    for row in verification_rows:
        timeline.append(
            {
                "time": datetime.fromtimestamp(float(row["started_at"] or 0), tz=timezone.utc)
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z"),
                "action": "verification_extract",
                "status": "success" if str(row["result_type"] or "") != "none" else "failed",
                "channel": row["channel"] or "",
                "code_found": row["code_found"],
                "duration_ms": int(row["duration_ms"] or 0),
            }
        )
    timeline.sort(key=lambda item: str(item.get("time") or ""), reverse=True)

    return {
        "kpi": {
            "audit_ops_24h": len(audit_rows),
            "notification_total_24h": len(notification_rows),
            "verification_events_24h": len(verification_rows),
        },
        "notification_stats": notification_stats,
        "op_type_dist": [
            {"action_group": key, "count": count}
            for key, count in sorted(op_type_map.items(), key=lambda item: (-item[1], item[0]))
        ],
        "timeline": timeline[: max(int(timeline_limit), 1)],
    }
