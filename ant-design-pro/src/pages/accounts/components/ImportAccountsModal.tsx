import {
  DeleteOutlined,
  FileTextOutlined,
  InboxOutlined,
  PlusOutlined,
  TableOutlined,
} from '@ant-design/icons';
import type { TableProps, UploadProps } from 'antd';
import {
  Alert,
  App,
  Button,
  Card,
  Descriptions,
  Divider,
  Empty,
  Flex,
  Form,
  Grid,
  Input,
  List,
  Modal,
  Radio,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  theme,
  Upload,
} from 'antd';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  type AccountImportDuplicateStrategy,
  type AccountImportItemResult,
  importStructuredAccounts,
  pickAccountErrorMessage,
  type StructuredAccountImportPayload,
  type StructuredAccountImportResponse,
  type StructuredImportAccount,
} from '@/services/outlook/accounts';

const { Dragger } = Upload;
const MAX_IMPORT_FILE_SIZE = 2 * 1024 * 1024;
const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

type ImportSourceMode = 'file' | 'paste' | 'fields';
type ImportStage = 'input' | 'preview' | 'result';
type PreviewStatus = 'ready' | 'duplicate' | 'error';

export type ImportDraftRow = StructuredImportAccount & {
  key: string;
  sourceIndex: number;
  sourceLabel: string;
  parseError?: string;
};

export type ImportPreviewRow = ImportDraftRow & {
  status: PreviewStatus;
  issue?: string;
};

export type ImportGroupOption = {
  label: React.ReactNode;
  value: number;
};

type ImportAccountsModalProps = {
  open: boolean;
  groupOptions: ImportGroupOption[];
  groupsLoading?: boolean;
  initialGroupId?: number;
  onOpenChange: (open: boolean) => void;
  onImported?: () => void | Promise<void>;
};

let rowSequence = 0;

function nextRowKey() {
  rowSequence += 1;
  return `import-account-${rowSequence}`;
}

export function createEmptyImportRow(sourceIndex = 1): ImportDraftRow {
  return {
    key: nextRowKey(),
    sourceIndex,
    sourceLabel: `第 ${sourceIndex} 行`,
    email: '',
    password: '',
    client_id: '',
    refresh_token: '',
  };
}

function parseCsvLine(line: string): string[] {
  const fields: string[] = [];
  let value = '';
  let quoted = false;

  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (char === '"') {
      if (quoted && line[index + 1] === '"') {
        value += '"';
        index += 1;
      } else {
        quoted = !quoted;
      }
    } else if (char === ',' && !quoted) {
      fields.push(value);
      value = '';
    } else {
      value += char;
    }
  }
  fields.push(value);
  return fields;
}

function splitLegacyLine(line: string): string[] | null {
  const delimiter = '----';
  const first = line.indexOf(delimiter);
  if (first >= 0) {
    const second = line.indexOf(delimiter, first + delimiter.length);
    const third =
      second >= 0 ? line.indexOf(delimiter, second + delimiter.length) : -1;
    if (second < 0 || third < 0) return null;
    return [
      line.slice(0, first),
      line.slice(first + delimiter.length, second),
      line.slice(second + delimiter.length, third),
      line.slice(third + delimiter.length),
    ];
  }

  if (line.includes('\t')) {
    const fields = line.split('\t');
    if (fields.length < 4) return null;
    return [fields[0], fields[1], fields[2], fields.slice(3).join('\t')];
  }

  if (line.includes(',')) {
    const fields = parseCsvLine(line);
    if (fields.length < 4) return null;
    return [fields[0], fields[1], fields[2], fields.slice(3).join(',')];
  }

  return null;
}

function isHeaderRow(fields: string[]) {
  const normalized = fields.slice(0, 4).map((field) =>
    field
      .replace(/^\uFEFF/, '')
      .trim()
      .toLowerCase(),
  );
  return (
    normalized[0] === 'email' &&
    normalized[1] === 'password' &&
    ['client_id', 'clientid'].includes(normalized[2]) &&
    ['refresh_token', 'refreshtoken'].includes(normalized[3])
  );
}

/**
 * 兼容四段分隔文本、Tab 文本和 CSV。四段格式只切前三个 `----`，
 * 因而 refresh_token 内部包含同样分隔符时不会被截断。
 */
export function parseAccountText(text: string): ImportDraftRow[] {
  const rows: ImportDraftRow[] = [];
  const sourceLines = String(text || '')
    .replace(/^\uFEFF/, '')
    .split(/\r?\n/);

  sourceLines.forEach((rawLine, lineOffset) => {
    const lineNumber = lineOffset + 1;
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) return;

    const fields = splitLegacyLine(line);
    if (fields && isHeaderRow(fields)) return;

    if (!fields) {
      rows.push({
        ...createEmptyImportRow(lineNumber),
        sourceIndex: lineNumber,
        sourceLabel: `第 ${lineNumber} 行`,
        email: line.split(/[\t,]/, 1)[0]?.trim() || '',
        parseError:
          '无法识别格式，请按 email、password、client_id、refresh_token 四个字段填写',
      });
      return;
    }

    rows.push({
      key: nextRowKey(),
      sourceIndex: lineNumber,
      sourceLabel: `第 ${lineNumber} 行`,
      email: fields[0].replace(/^\uFEFF/, '').trim(),
      password: fields[1].trim(),
      client_id: fields[2].trim(),
      refresh_token: fields[3].trim(),
    });
  });

  return rows;
}

function validateImportRow(row: ImportDraftRow): string | undefined {
  if (row.parseError) return row.parseError;
  if (!row.email) return 'email 不能为空';
  if (!EMAIL_PATTERN.test(row.email)) return 'email 格式不正确';
  if (!row.client_id) return 'client_id 不能为空';
  if (!row.refresh_token) return 'refresh_token 不能为空';
  return undefined;
}

export function buildImportPreview(rows: ImportDraftRow[]): ImportPreviewRow[] {
  const firstIndexByEmail = new Map<string, number>();

  return rows.map((row) => {
    const validationError = validateImportRow(row);
    if (validationError) {
      return { ...row, status: 'error', issue: validationError };
    }

    const normalizedEmail = row.email.trim().toLowerCase();
    const firstIndex = firstIndexByEmail.get(normalizedEmail);
    if (firstIndex != null) {
      return {
        ...row,
        status: 'duplicate',
        issue: `与第 ${firstIndex} 行重复`,
      };
    }
    firstIndexByEmail.set(normalizedEmail, row.sourceIndex);
    return { ...row, status: 'ready' };
  });
}

function hasDraftContent(row: ImportDraftRow) {
  return Boolean(
    row.email.trim() ||
      row.password.trim() ||
      row.client_id.trim() ||
      row.refresh_token.trim(),
  );
}

function maskSecret(value: string) {
  const normalized = String(value || '');
  if (!normalized) return '未填写';
  if (normalized.length <= 8) return '••••••••';
  return `${normalized.slice(0, 4)}••••${normalized.slice(-4)}`;
}

function resultStatusMeta(status: AccountImportItemResult['status']) {
  const map = {
    imported: { color: 'success', label: '已新增' },
    overwritten: { color: 'processing', label: '已覆盖' },
    skipped: { color: 'warning', label: '已跳过' },
    failed: { color: 'error', label: '失败' },
  } as const;
  return map[status] || map.failed;
}

const ImportAccountsModal: React.FC<ImportAccountsModalProps> = ({
  open,
  groupOptions,
  groupsLoading = false,
  initialGroupId,
  onOpenChange,
  onImported,
}) => {
  const { message } = App.useApp();
  const screens = Grid.useBreakpoint();
  const { token } = theme.useToken();
  const wasOpen = useRef(false);
  const [stage, setStage] = useState<ImportStage>('input');
  const [sourceMode, setSourceMode] = useState<ImportSourceMode>('paste');
  const [pasteText, setPasteText] = useState('');
  const [fileText, setFileText] = useState('');
  const [fileName, setFileName] = useState('');
  const [fieldRows, setFieldRows] = useState<ImportDraftRow[]>([
    createEmptyImportRow(),
  ]);
  const [groupId, setGroupId] = useState<number | undefined>(initialGroupId);
  const [duplicateStrategy, setDuplicateStrategy] =
    useState<AccountImportDuplicateStrategy>('skip');
  const [previewRows, setPreviewRows] = useState<ImportPreviewRow[]>([]);
  const [result, setResult] = useState<StructuredAccountImportResponse | null>(
    null,
  );
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open && !wasOpen.current) {
      setStage('input');
      setSourceMode('paste');
      setPasteText('');
      setFileText('');
      setFileName('');
      setFieldRows([createEmptyImportRow()]);
      setGroupId(initialGroupId);
      setDuplicateStrategy('skip');
      setPreviewRows([]);
      setResult(null);
      setSubmitting(false);
    }
    wasOpen.current = open;
  }, [initialGroupId, open]);

  const previewSummary = useMemo(() => {
    const errors = previewRows.filter((row) => row.status === 'error').length;
    const duplicates = previewRows.filter(
      (row) => row.status === 'duplicate',
    ).length;
    return {
      total: previewRows.length,
      ready: previewRows.length - errors - duplicates,
      duplicates,
      errors,
      submittable: previewRows.length - errors,
    };
  }, [previewRows]);

  const currentDraftRows = () => {
    if (sourceMode === 'fields') {
      return fieldRows.filter(hasDraftContent).map((row, index) => ({
        ...row,
        sourceIndex: index + 1,
        sourceLabel: `第 ${index + 1} 行`,
      }));
    }
    return parseAccountText(sourceMode === 'file' ? fileText : pasteText);
  };

  const openPreview = () => {
    const rows = currentDraftRows();
    if (!rows.length) {
      message.warning('请先添加至少一个 Microsoft 邮箱账号');
      return;
    }
    setPreviewRows(buildImportPreview(rows));
    setResult(null);
    setStage('preview');
  };

  const close = () => {
    if (!submitting) onOpenChange(false);
  };

  const updateFieldRow = (
    key: string,
    field: keyof StructuredImportAccount,
    value: string,
  ) => {
    setFieldRows((rows) =>
      rows.map((row) => (row.key === key ? { ...row, [field]: value } : row)),
    );
  };

  const removeFieldRow = (key: string) => {
    setFieldRows((rows) => {
      const next = rows.filter((row) => row.key !== key);
      return next.length ? next : [createEmptyImportRow()];
    });
  };

  const addFieldRow = () => {
    setFieldRows((rows) => [...rows, createEmptyImportRow(rows.length + 1)]);
  };

  const beforeUpload: UploadProps['beforeUpload'] = async (file) => {
    if (file.size > MAX_IMPORT_FILE_SIZE) {
      message.error('文件不能超过 2 MB');
      return Upload.LIST_IGNORE;
    }
    try {
      const content = await file.text();
      setFileText(content);
      setFileName(file.name);
      setStage('input');
      message.success(`已读取 ${file.name}，文件不会上传到第三方`);
    } catch (error: any) {
      message.error(error?.message || '读取文件失败');
    }
    return Upload.LIST_IGNORE;
  };

  const submitImport = async () => {
    const validRows = previewRows.filter((row) => row.status !== 'error');
    if (!validRows.length) {
      message.error('没有可导入的有效账号，请返回修正字段');
      return;
    }

    const payload: StructuredAccountImportPayload = {
      accounts: validRows.map((row) => ({
        email: row.email.trim(),
        password: row.password,
        client_id: row.client_id.trim(),
        refresh_token: row.refresh_token.trim(),
      })),
      duplicate_strategy: duplicateStrategy,
    };
    if (groupId != null) payload.group_id = groupId;

    setSubmitting(true);
    try {
      const response = await importStructuredAccounts(payload);
      setResult(response);
      setStage('result');
      if (response?.success !== false) {
        message.success(response.message || '邮箱导入完成');
        await onImported?.();
      } else {
        message.warning(pickAccountErrorMessage(response, '导入未完成'));
      }
    } catch (error: any) {
      const response = error?.response?.data as
        | StructuredAccountImportResponse
        | undefined;
      if (response?.summary || response?.results || response?.errors) {
        setResult(response);
        setStage('result');
        message.warning(pickAccountErrorMessage(response, '导入未完成'));
      } else {
        message.error(
          pickAccountErrorMessage(
            response,
            error?.message || '导入失败，请稍后重试',
          ),
        );
      }
    } finally {
      setSubmitting(false);
    }
  };

  const previewColumns: TableProps<ImportPreviewRow>['columns'] = [
    {
      title: '行',
      dataIndex: 'sourceIndex',
      width: 64,
    },
    {
      title: 'email',
      dataIndex: 'email',
      ellipsis: true,
    },
    {
      title: 'password',
      dataIndex: 'password',
      width: 130,
      render: (value) => maskSecret(value),
    },
    {
      title: 'client_id',
      dataIndex: 'client_id',
      width: 170,
      ellipsis: true,
    },
    {
      title: 'refresh_token',
      dataIndex: 'refresh_token',
      width: 170,
      render: (value) => maskSecret(value),
    },
    {
      title: '检查结果',
      key: 'status',
      width: 180,
      render: (_value, row) => {
        if (row.status === 'ready') return <Tag color="success">待新增</Tag>;
        if (row.status === 'duplicate') {
          return (
            <Space size={4} wrap>
              <Tag color="warning">输入重复</Tag>
              <Typography.Text type="secondary">{row.issue}</Typography.Text>
            </Space>
          );
        }
        return (
          <Space size={4} direction="vertical">
            <Tag color="error">格式错误</Tag>
            <Typography.Text type="danger">{row.issue}</Typography.Text>
          </Space>
        );
      },
    },
  ];

  const resultColumns: TableProps<AccountImportItemResult>['columns'] = [
    { title: '序号', dataIndex: 'index', width: 72 },
    { title: 'email', dataIndex: 'email', ellipsis: true },
    {
      title: '结果',
      dataIndex: 'status',
      width: 110,
      render: (status: AccountImportItemResult['status']) => {
        const meta = resultStatusMeta(status);
        return <Tag color={meta.color}>{meta.label}</Tag>;
      },
    },
    {
      title: '说明',
      dataIndex: 'error',
      render: (value) => value || '--',
    },
  ];

  const desktopFieldColumns: TableProps<ImportDraftRow>['columns'] = [
    {
      title: '#',
      width: 48,
      render: (_value, _row, index) => index + 1,
    },
    {
      title: 'email *',
      width: 220,
      render: (_value, row) => (
        <Input
          aria-label={`第 ${row.sourceIndex} 行 email`}
          type="email"
          value={row.email}
          placeholder="name@outlook.com"
          onChange={(event) =>
            updateFieldRow(row.key, 'email', event.target.value)
          }
        />
      ),
    },
    {
      title: 'password（可选）',
      width: 190,
      render: (_value, row) => (
        <Input.Password
          aria-label={`第 ${row.sourceIndex} 行 password`}
          value={row.password}
          placeholder="邮箱密码"
          onChange={(event) =>
            updateFieldRow(row.key, 'password', event.target.value)
          }
        />
      ),
    },
    {
      title: 'client_id *',
      width: 220,
      render: (_value, row) => (
        <Input
          aria-label={`第 ${row.sourceIndex} 行 client_id`}
          value={row.client_id}
          placeholder="Microsoft Client ID"
          onChange={(event) =>
            updateFieldRow(row.key, 'client_id', event.target.value)
          }
        />
      ),
    },
    {
      title: 'refresh_token *',
      width: 260,
      render: (_value, row) => (
        <Input.Password
          aria-label={`第 ${row.sourceIndex} 行 refresh_token`}
          value={row.refresh_token}
          placeholder="Microsoft Refresh Token"
          onChange={(event) =>
            updateFieldRow(row.key, 'refresh_token', event.target.value)
          }
        />
      ),
    },
    {
      title: '',
      width: 52,
      render: (_value, row) => (
        <Button
          type="text"
          danger
          aria-label={`删除第 ${row.sourceIndex} 行`}
          icon={<DeleteOutlined />}
          onClick={() => removeFieldRow(row.key)}
        />
      ),
    },
  ];

  const renderFieldInput = (
    row: ImportDraftRow,
    field: keyof StructuredImportAccount,
    label: string,
    required = false,
  ) => {
    const commonProps = {
      'aria-label': `${row.sourceLabel} ${field}`,
      value: row[field],
      placeholder:
        field === 'email'
          ? 'name@outlook.com'
          : field === 'password'
            ? '邮箱密码'
            : field === 'client_id'
              ? 'Microsoft Client ID'
              : 'Microsoft Refresh Token',
      onChange: (event: React.ChangeEvent<HTMLInputElement>) =>
        updateFieldRow(row.key, field, event.target.value),
    };

    return (
      <Form.Item
        label={`${label}${required ? ' *' : '（可选）'}`}
        style={{ marginBottom: 12 }}
      >
        {field === 'password' || field === 'refresh_token' ? (
          <Input.Password {...commonProps} />
        ) : (
          <Input type={field === 'email' ? 'email' : 'text'} {...commonProps} />
        )}
      </Form.Item>
    );
  };

  const inputContent = (
    <>
      <Alert
        showIcon
        type="info"
        message="只导入 Microsoft 邮箱"
        description="四个字段依次为 email、password、client_id、refresh_token；password 可以留空。分组不选时会进入默认分组。凭据只提交到当前 MailDeck 服务。"
        style={{ marginBottom: 16 }}
      />

      <Form layout="vertical">
        <Flex gap={16} wrap="wrap">
          <Form.Item
            label="目标分组（可选）"
            style={{ flex: '1 1 280px', marginBottom: 12 }}
            extra="留空则导入默认分组，不需要先新建分组。"
          >
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              value={groupId}
              loading={groupsLoading}
              options={groupOptions}
              placeholder="默认分组"
              onChange={setGroupId}
            />
          </Form.Item>
          <Form.Item
            label="遇到数据库中已存在的邮箱"
            style={{ flex: '1 1 360px', marginBottom: 12 }}
          >
            <Radio.Group
              value={duplicateStrategy}
              onChange={(event) => setDuplicateStrategy(event.target.value)}
            >
              <Radio value="skip">跳过，保留原账号</Radio>
              <Radio value="overwrite">覆盖凭据</Radio>
            </Radio.Group>
          </Form.Item>
        </Flex>
      </Form>

      <Tabs
        activeKey={sourceMode}
        onChange={(key) => {
          setSourceMode(key as ImportSourceMode);
          setStage('input');
        }}
        items={[
          {
            key: 'file',
            label: (
              <Space size={6}>
                <FileTextOutlined />
                文件
              </Space>
            ),
            children: (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                <Dragger
                  accept=".txt,.csv,text/plain,text/csv"
                  multiple={false}
                  maxCount={1}
                  showUploadList={false}
                  beforeUpload={beforeUpload}
                >
                  <p className="ant-upload-drag-icon">
                    <InboxOutlined />
                  </p>
                  <p className="ant-upload-text">点击或拖入 TXT / CSV 文件</p>
                  <p className="ant-upload-hint">
                    支持 `----`、Tab、CSV；首行可以是字段名；最大 2 MB
                  </p>
                </Dragger>
                {fileName ? (
                  <Alert
                    type="success"
                    showIcon
                    message={`已读取：${fileName}`}
                    description={`识别到 ${parseAccountText(fileText).length} 行账号数据`}
                  />
                ) : null}
              </Space>
            ),
          },
          {
            key: 'paste',
            label: (
              <Space size={6}>
                <InboxOutlined />
                粘贴
              </Space>
            ),
            children: (
              <Form.Item
                label="每行一个账号"
                extra="兼容旧格式：email----password----client_id----refresh_token。refresh_token 中包含 ---- 时会完整保留。"
                style={{ marginBottom: 0 }}
              >
                <Input.TextArea
                  aria-label="粘贴 Microsoft 邮箱账号"
                  value={pasteText}
                  rows={screens.md ? 10 : 8}
                  placeholder="name@outlook.com----password----client_id----refresh_token"
                  onChange={(event) => {
                    setPasteText(event.target.value);
                    setStage('input');
                  }}
                  style={{ fontFamily: token.fontFamilyCode }}
                />
              </Form.Item>
            ),
          },
          {
            key: 'fields',
            label: (
              <Space size={6}>
                <TableOutlined />
                按字段填写
              </Space>
            ),
            children: (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                {screens.lg ? (
                  <Table<ImportDraftRow>
                    rowKey="key"
                    size="small"
                    pagination={false}
                    dataSource={fieldRows}
                    columns={desktopFieldColumns}
                    scroll={{ x: 990 }}
                  />
                ) : (
                  <Space
                    direction="vertical"
                    size={12}
                    style={{ width: '100%' }}
                  >
                    {fieldRows.map((row, index) => (
                      <Card
                        key={row.key}
                        size="small"
                        title={`账号 ${index + 1}`}
                        extra={
                          <Button
                            type="text"
                            danger
                            aria-label={`删除第 ${index + 1} 行`}
                            icon={<DeleteOutlined />}
                            onClick={() => removeFieldRow(row.key)}
                          />
                        }
                      >
                        {renderFieldInput(row, 'email', 'email', true)}
                        {renderFieldInput(row, 'password', 'password')}
                        {renderFieldInput(row, 'client_id', 'client_id', true)}
                        {renderFieldInput(
                          row,
                          'refresh_token',
                          'refresh_token',
                          true,
                        )}
                      </Card>
                    ))}
                  </Space>
                )}
                <Button icon={<PlusOutlined />} onClick={addFieldRow}>
                  添加一行
                </Button>
              </Space>
            ),
          },
        ]}
      />
    </>
  );

  const previewContent = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Flex gap={12} wrap="wrap">
        <Card size="small" style={{ flex: '1 1 130px' }}>
          <Statistic title="读取" value={previewSummary.total} suffix="行" />
        </Card>
        <Card size="small" style={{ flex: '1 1 130px' }}>
          <Statistic
            title="预计新增"
            value={previewSummary.ready}
            valueStyle={{ color: token.colorSuccess }}
          />
        </Card>
        <Card size="small" style={{ flex: '1 1 130px' }}>
          <Statistic
            title="本批重复"
            value={previewSummary.duplicates}
            valueStyle={{ color: token.colorWarning }}
          />
        </Card>
        <Card size="small" style={{ flex: '1 1 130px' }}>
          <Statistic
            title="格式错误"
            value={previewSummary.errors}
            valueStyle={{ color: token.colorError }}
          />
        </Card>
      </Flex>

      <Alert
        showIcon
        type={previewSummary.errors ? 'warning' : 'info'}
        message={
          previewSummary.errors
            ? `${previewSummary.errors} 行格式错误不会提交，其余有效行可以继续导入。`
            : '格式检查通过，可以开始导入。'
        }
        description={`本地预览只识别本批重复；数据库中已经存在的邮箱会在提交时按“${
          duplicateStrategy === 'skip' ? '跳过' : '覆盖凭据'
        }”处理，并逐行返回结果。`}
      />

      {screens.md ? (
        <Table<ImportPreviewRow>
          rowKey="key"
          size="small"
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
          dataSource={previewRows}
          columns={previewColumns}
          scroll={{ x: 900 }}
        />
      ) : (
        <List
          dataSource={previewRows}
          locale={{ emptyText: <Empty description="没有预览数据" /> }}
          renderItem={(row) => (
            <List.Item>
              <Card size="small" style={{ width: '100%' }}>
                <Descriptions column={1} size="small">
                  <Descriptions.Item label={row.sourceLabel}>
                    {row.status === 'ready' ? (
                      <Tag color="success">待新增</Tag>
                    ) : row.status === 'duplicate' ? (
                      <Tag color="warning">输入重复</Tag>
                    ) : (
                      <Tag color="error">格式错误</Tag>
                    )}
                  </Descriptions.Item>
                  <Descriptions.Item label="email">
                    <Typography.Text copyable ellipsis>
                      {row.email || '--'}
                    </Typography.Text>
                  </Descriptions.Item>
                  <Descriptions.Item label="client_id">
                    <Typography.Text ellipsis>
                      {row.client_id || '--'}
                    </Typography.Text>
                  </Descriptions.Item>
                  <Descriptions.Item label="refresh_token">
                    {maskSecret(row.refresh_token)}
                  </Descriptions.Item>
                  {row.issue ? (
                    <Descriptions.Item label="说明">
                      <Typography.Text
                        type={row.status === 'error' ? 'danger' : 'warning'}
                      >
                        {row.issue}
                      </Typography.Text>
                    </Descriptions.Item>
                  ) : null}
                </Descriptions>
              </Card>
            </List.Item>
          )}
        />
      )}
    </Space>
  );

  const resultSummary = result?.summary;
  const resultContent = (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert
        showIcon
        type={result?.success === false ? 'warning' : 'success'}
        message={
          result?.message ||
          (result?.success === false ? '导入未完成' : '导入完成')
        }
        description={
          previewSummary.errors
            ? `${previewSummary.errors} 行本地格式错误未提交，请返回修改后再导入。`
            : undefined
        }
      />

      <Flex gap={12} wrap="wrap">
        {[
          ['新增', resultSummary?.imported || 0, token.colorSuccess],
          ['覆盖', resultSummary?.overwritten || 0, token.colorInfo],
          ['跳过', resultSummary?.skipped || 0, token.colorWarning],
          ['失败', resultSummary?.failed || 0, token.colorError],
        ].map(([title, value, color]) => (
          <Card key={String(title)} size="small" style={{ flex: '1 1 120px' }}>
            <Statistic
              title={String(title)}
              value={Number(value)}
              valueStyle={{ color: String(color) }}
            />
          </Card>
        ))}
      </Flex>

      <Divider titlePlacement="start">逐行结果</Divider>
      {result?.results?.length ? (
        screens.md ? (
          <Table<AccountImportItemResult>
            rowKey={(row) => `${row.index}-${row.email || ''}`}
            size="small"
            pagination={{ pageSize: 20, hideOnSinglePage: true }}
            dataSource={result.results}
            columns={resultColumns}
          />
        ) : (
          <List
            dataSource={result.results}
            renderItem={(item) => {
              const meta = resultStatusMeta(item.status);
              return (
                <List.Item>
                  <Flex vertical gap={4} style={{ width: '100%' }}>
                    <Flex justify="space-between" gap={8}>
                      <Typography.Text ellipsis>
                        {item.email || `第 ${item.index} 行`}
                      </Typography.Text>
                      <Tag color={meta.color}>{meta.label}</Tag>
                    </Flex>
                    {item.error ? (
                      <Typography.Text type="danger">
                        {item.error}
                      </Typography.Text>
                    ) : null}
                  </Flex>
                </List.Item>
              );
            }}
          />
        )
      ) : (
        <Empty description="服务端没有返回逐行结果" />
      )}

      {result?.errors?.length ? (
        <Alert
          type="error"
          showIcon
          message="错误明细"
          description={
            <List
              size="small"
              dataSource={result.errors}
              renderItem={(item) => (
                <List.Item>
                  第 {item.index || item.line || '?'} 行
                  {item.email ? `（${item.email}）` : ''}：{item.error}
                </List.Item>
              )}
            />
          }
        />
      ) : null}
    </Space>
  );

  const footer =
    stage === 'input'
      ? [
          <Button key="cancel" onClick={close}>
            取消
          </Button>,
          <Button key="preview" type="primary" onClick={openPreview}>
            校验并预览
          </Button>,
        ]
      : stage === 'preview'
        ? [
            <Button key="cancel" onClick={close}>
              取消
            </Button>,
            <Button key="back" onClick={() => setStage('input')}>
              返回修改
            </Button>,
            <Button
              key="import"
              type="primary"
              loading={submitting}
              disabled={!previewSummary.submittable}
              onClick={() => void submitImport()}
            >
              导入 {previewSummary.submittable} 个有效账号
            </Button>,
          ]
        : [
            <Button
              key="again"
              onClick={() => {
                setStage('input');
                setPreviewRows([]);
                setResult(null);
              }}
            >
              继续导入
            </Button>,
            <Button key="done" type="primary" onClick={close}>
              完成
            </Button>,
          ];

  return (
    <Modal
      open={open}
      title="导入 Microsoft 邮箱"
      width={screens.lg ? 1000 : 'calc(100vw - 24px)'}
      centered={!!screens.md}
      style={screens.md ? undefined : { top: 12, paddingBottom: 12 }}
      styles={{
        body: {
          maxHeight: screens.md
            ? 'calc(100vh - 220px)'
            : 'calc(100dvh - 160px)',
          overflowY: 'auto',
          paddingInline: screens.sm ? undefined : 4,
        },
      }}
      destroyOnHidden
      maskClosable={!submitting}
      keyboard={!submitting}
      closable={!submitting}
      onCancel={close}
      footer={footer}
    >
      {stage === 'input'
        ? inputContent
        : stage === 'preview'
          ? previewContent
          : resultContent}
    </Modal>
  );
};

export default ImportAccountsModal;
