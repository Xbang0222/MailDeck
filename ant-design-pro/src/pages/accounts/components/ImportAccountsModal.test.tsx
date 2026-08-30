import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { App } from 'antd';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ImportAccountsModal, {
  buildImportPreview,
  parseAccountText,
} from './ImportAccountsModal';

const { importStructuredAccountsMock } = vi.hoisted(() => ({
  importStructuredAccountsMock: vi.fn(),
}));

vi.mock('@/services/outlook/accounts', async (importOriginal) => {
  const original =
    await importOriginal<typeof import('@/services/outlook/accounts')>();
  return {
    ...original,
    importStructuredAccounts: importStructuredAccountsMock,
  };
});

describe('ImportAccountsModal parser', () => {
  it('保留旧四段格式 refresh_token 中的 ----', () => {
    const [row] = parseAccountText(
      'alice@outlook.com----secret----client-id----refresh----token----tail',
    );

    expect(row).toMatchObject({
      email: 'alice@outlook.com',
      password: 'secret',
      client_id: 'client-id',
      refresh_token: 'refresh----token----tail',
      sourceIndex: 1,
    });
  });

  it('解析带表头的 CSV 和 Tab 文本', () => {
    const rows = parseAccountText(
      [
        'email,password,client_id,refresh_token',
        'alice@outlook.com,"pass,word",client-a,"refresh,token"',
        'bob@outlook.com\tpassword-b\tclient-b\trefresh-b',
      ].join('\n'),
    );

    expect(rows).toHaveLength(2);
    expect(rows[0]).toMatchObject({
      email: 'alice@outlook.com',
      password: 'pass,word',
      client_id: 'client-a',
      refresh_token: 'refresh,token',
      sourceIndex: 2,
    });
    expect(rows[1]).toMatchObject({
      email: 'bob@outlook.com',
      password: 'password-b',
      client_id: 'client-b',
      refresh_token: 'refresh-b',
      sourceIndex: 3,
    });
  });

  it('逐行标记格式错误和本批重复', () => {
    const preview = buildImportPreview(
      parseAccountText(
        [
          'alice@outlook.com----password----client-a----refresh-a',
          'ALICE@OUTLOOK.COM----password-2----client-b----refresh-b',
          'not-an-email----password----client-c----refresh-c',
          'bob@outlook.com----password--------refresh-d',
          'unrecognized line',
        ].join('\n'),
      ),
    );

    expect(preview.map(({ status }) => status)).toEqual([
      'ready',
      'duplicate',
      'error',
      'error',
      'error',
    ]);
    expect(preview[1].issue).toBe('与第 1 行重复');
    expect(preview[2].issue).toBe('email 格式不正确');
    expect(preview[3].issue).toBe('client_id 不能为空');
    expect(preview[4].issue).toContain('无法识别格式');
  });
});

describe('ImportAccountsModal submit', () => {
  beforeEach(() => {
    importStructuredAccountsMock.mockReset();
    importStructuredAccountsMock.mockResolvedValue({
      success: true,
      message: '导入完成',
      summary: {
        mode: 'structured',
        total: 1,
        imported: 1,
        overwritten: 0,
        skipped: 0,
        failed: 0,
        duplicate_strategy: 'skip',
      },
      results: [{ index: 1, email: 'alice@outlook.com', status: 'imported' }],
      errors: [],
    });
  });

  it('不选分组时提交结构化账号，并显式传递重复策略', async () => {
    const onImported = vi.fn();
    render(
      <App>
        <ImportAccountsModal
          open
          groupOptions={[]}
          onOpenChange={vi.fn()}
          onImported={onImported}
        />
      </App>,
    );

    fireEvent.change(screen.getByLabelText('粘贴 Microsoft 邮箱账号'), {
      target: {
        value: 'alice@outlook.com----password----client-a----refresh----tail',
      },
    });
    fireEvent.click(screen.getByRole('button', { name: '校验并预览' }));
    fireEvent.click(
      await screen.findByRole('button', { name: '导入 1 个有效账号' }),
    );

    await waitFor(() => {
      expect(importStructuredAccountsMock).toHaveBeenCalledWith({
        accounts: [
          {
            email: 'alice@outlook.com',
            password: 'password',
            client_id: 'client-a',
            refresh_token: 'refresh----tail',
          },
        ],
        duplicate_strategy: 'skip',
      });
    });
    expect(onImported).toHaveBeenCalledTimes(1);
    expect(await screen.findByText('逐行结果')).toBeInTheDocument();
  });

  it('可将重复策略切为覆盖，并沿用当前分组', async () => {
    render(
      <App>
        <ImportAccountsModal
          open
          initialGroupId={7}
          groupOptions={[{ label: '工作邮箱', value: 7 }]}
          onOpenChange={vi.fn()}
        />
      </App>,
    );

    fireEvent.click(screen.getByLabelText('覆盖凭据'));
    fireEvent.change(screen.getByLabelText('粘贴 Microsoft 邮箱账号'), {
      target: {
        value: 'bob@outlook.com----password----client-b----refresh-token-b',
      },
    });
    fireEvent.click(screen.getByRole('button', { name: '校验并预览' }));
    fireEvent.click(
      await screen.findByRole('button', { name: '导入 1 个有效账号' }),
    );

    await waitFor(() => {
      expect(importStructuredAccountsMock).toHaveBeenCalledWith(
        expect.objectContaining({
          group_id: 7,
          duplicate_strategy: 'overwrite',
        }),
      );
    });
  });
});
