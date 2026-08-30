import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchAccountPassword } from './accounts';
import { outlookRequest } from './request';

vi.mock('./request', () => ({
  outlookRequest: vi.fn(),
}));

describe('fetchAccountPassword', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('uses the authenticated POST credential endpoint without requesting refresh tokens', async () => {
    vi.mocked(outlookRequest).mockResolvedValue({
      success: true,
      password: 'mailbox-password',
    });

    const result = await fetchAccountPassword(42);

    expect(result).toEqual({
      success: true,
      password: 'mailbox-password',
    });
    expect(outlookRequest).toHaveBeenCalledWith(
      '/api/accounts/42/password',
      expect.objectContaining({
        method: 'POST',
        data: {},
        skipErrorHandler: true,
      }),
    );
    expect(outlookRequest).not.toHaveBeenCalledWith(
      expect.stringContaining('refresh'),
      expect.anything(),
    );
  });

  it('keeps the IMAP credential response shape available to the edit form', async () => {
    vi.mocked(outlookRequest).mockResolvedValue({
      success: true,
      imap_password: 'imap-app-password',
    });

    await expect(fetchAccountPassword(7)).resolves.toMatchObject({
      success: true,
      imap_password: 'imap-app-password',
    });
  });
});
