import { outlookRequest } from './request';

export type AppSettings = Record<string, any>;

export async function fetchSettings() {
  return outlookRequest<{ success: boolean; settings?: AppSettings; error?: any }>(
    '/api/settings',
    { method: 'GET', skipErrorHandler: true },
  );
}

export async function updateSettings(partial: AppSettings) {
  return outlookRequest<{ success: boolean; message?: string; error?: any }>(
    '/api/settings',
    {
      method: 'PUT',
      data: partial,
      skipErrorHandler: true,
    },
  );
}

export const POLLING_INTERVAL_MIN = 3;
export const POLLING_INTERVAL_MAX = 300;
export const POLLING_COUNT_MIN = 0;
export const POLLING_COUNT_MAX = 100;

export function normalizePollingSettings(interval: number, maxCount: number) {
  const parsedInterval = Math.trunc(Number(interval));
  const parsedMaxCount = Math.trunc(Number(maxCount));
  return {
    polling_interval: Number.isFinite(parsedInterval)
      ? Math.min(POLLING_INTERVAL_MAX, Math.max(POLLING_INTERVAL_MIN, parsedInterval))
      : 10,
    polling_count: Number.isFinite(parsedMaxCount)
      ? Math.min(POLLING_COUNT_MAX, Math.max(POLLING_COUNT_MIN, parsedMaxCount))
      : 5,
  };
}

export async function updatePollingSettings(interval: number, maxCount: number) {
  return updateSettings(normalizePollingSettings(interval, maxCount));
}

export async function fetchHealth() {
  return outlookRequest<{ status?: string; version?: string }>('/healthz', {
    method: 'GET',
    skipErrorHandler: true,
  });
}

export async function testTelegram() {
  return outlookRequest<{ success: boolean; message?: string; error?: any }>(
    '/api/settings/telegram-test',
    { method: 'POST', data: {}, skipErrorHandler: true },
  );
}

export async function testEmailNotification() {
  return outlookRequest<{ success: boolean; message?: string; error?: any }>(
    '/api/settings/email-test',
    { method: 'POST', data: {}, skipErrorHandler: true },
  );
}

export type WebhookTestResponse = {
  success: boolean;
  message?: string;
  message_en?: string;
  url?: string;
  status_code?: number;
  duration_ms?: number;
  attempts?: number;
  error?: any;
};

export async function testWebhook(body: Record<string, any> = {}) {
  return outlookRequest<WebhookTestResponse>(
    '/api/settings/webhook-test',
    { method: 'POST', data: body, skipErrorHandler: true },
  );
}

export async function validateCron(cron: string) {
  return outlookRequest<{ success: boolean; message?: string; error?: any }>(
    '/api/settings/validate-cron',
    {
      method: 'POST',
      data: { cron_expression: cron },
      skipErrorHandler: true,
    },
  );
}

export function pickSettingsError(payload: any, fallback = '请求失败'): string {
  if (!payload) return fallback;
  if (typeof payload.error === 'string' && payload.error) return payload.error;
  if (payload.error && typeof payload.error === 'object') {
    return (
      payload.error.message ||
      payload.error.message_en ||
      payload.error.code ||
      fallback
    );
  }
  if (typeof payload.message === 'string' && payload.message) return payload.message;
  return fallback;
}
