import type { AccountListParams } from '@/services/outlook/accounts';

type MailboxAccountQueryInput = {
  groupId?: number;
  page?: number;
  search?: string;
};

type MailboxAccountIdentity = {
  email: string;
};

/**
 * 邮箱工作台账号查询规则：
 * - 无搜索词时尊重当前分组；
 * - 有搜索词时默认全局搜索，不让分组成为搜索前置条件；
 * - 始终使用后端分页，避免只在首屏账号里做本地过滤。
 */
export function buildMailboxAccountQuery({
  groupId,
  page = 1,
  search = '',
}: MailboxAccountQueryInput): AccountListParams {
  const normalizedSearch = search.trim();
  return {
    page: Math.max(1, page),
    page_size: 100,
    ...(normalizedSearch
      ? { search: normalizedSearch }
      : groupId != null
        ? { group_id: groupId }
        : {}),
    sort_by: 'refresh_time',
    sort_order: 'asc',
  };
}

/** 搜索结果稳定后，避免右侧继续展示已不在结果集中的旧账号。 */
export function shouldResetMailboxSelection({
  accounts,
  queryReady,
  search,
  selectedEmail,
}: {
  accounts: readonly MailboxAccountIdentity[];
  queryReady: boolean;
  search: string;
  selectedEmail?: string;
}): boolean {
  if (!queryReady || !search.trim() || !selectedEmail) return false;
  const normalizedSelected = selectedEmail.toLowerCase();
  return !accounts.some(
    (account) => account.email.toLowerCase() === normalizedSelected,
  );
}
