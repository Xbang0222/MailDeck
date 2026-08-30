import { describe, expect, it } from 'vitest';
import {
  buildMailboxAccountQuery,
  shouldResetMailboxSelection,
} from './mailboxAccounts';

describe('buildMailboxAccountQuery', () => {
  it('keeps the selected group when there is no search term', () => {
    expect(buildMailboxAccountQuery({ groupId: 7, page: 2 })).toMatchObject({
      group_id: 7,
      page: 2,
      page_size: 100,
    });
  });

  it('searches globally even when a group is selected', () => {
    const params = buildMailboxAccountQuery({
      groupId: 7,
      search: ' target@example.com ',
    });
    expect(params).toMatchObject({
      search: 'target@example.com',
      page: 1,
      page_size: 100,
    });
    expect(params).not.toHaveProperty('group_id');
  });

  it('includes ungrouped accounts by omitting group_id in all-mail mode', () => {
    expect(buildMailboxAccountQuery({})).not.toHaveProperty('group_id');
  });
});

describe('shouldResetMailboxSelection', () => {
  it('clears an old selection after a global search excludes it', () => {
    expect(
      shouldResetMailboxSelection({
        accounts: [{ email: 'matched@example.com' }],
        queryReady: true,
        search: 'matched',
        selectedEmail: 'old@example.com',
      }),
    ).toBe(true);
  });

  it('keeps the selection while loading or when it remains visible', () => {
    const input = {
      accounts: [{ email: 'Selected@Example.com' }],
      search: 'selected',
      selectedEmail: 'selected@example.com',
    };
    expect(
      shouldResetMailboxSelection({ ...input, queryReady: false }),
    ).toBe(false);
    expect(
      shouldResetMailboxSelection({ ...input, queryReady: true }),
    ).toBe(false);
  });
});
