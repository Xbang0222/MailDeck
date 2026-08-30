import {
  BellOutlined,
  LockOutlined,
  ReloadOutlined,
  SaveOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import { PageContainer, ProCard } from '@ant-design/pro-components';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  App,
  Button,
  Col,
  Form,
  Input,
  InputNumber,
  Row,
  Space,
  Switch,
  Typography,
} from 'antd';
import React, { useCallback, useEffect, useState } from 'react';
import { useUnsavedChangesGuard } from '@/hooks/useUnsavedChangesGuard';
import {
  fetchSettings,
  POLLING_COUNT_MAX,
  POLLING_COUNT_MIN,
  POLLING_INTERVAL_MAX,
  POLLING_INTERVAL_MIN,
  pickSettingsError,
  testEmailNotification,
  testTelegram,
  testWebhook,
  updateSettings,
  validateCron,
} from '@/services/outlook/settings';

type SettingsForm = {
  enable_auto_polling?: boolean;
  polling_interval?: number;
  polling_count?: number;
  enable_scheduled_refresh?: boolean;
  use_cron_schedule?: boolean;
  refresh_cron?: string;
  refresh_interval_days?: number;
  refresh_delay_seconds?: number;
  email_notification_enabled?: boolean;
  email_notification_recipient?: string;
  telegram_bot_token?: string;
  telegram_chat_id?: string;
  telegram_poll_interval?: number;
  telegram_proxy_url?: string;
  webhook_notification_enabled?: boolean;
  webhook_notification_url?: string;
  webhook_notification_token?: string;
  login_password?: string;
  login_password_confirm?: string;
};

const SettingsPage: React.FC = () => {
  const { message, modal } = App.useApp();
  const [form] = Form.useForm<SettingsForm>();
  const queryClient = useQueryClient();
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState<string>();

  const settingsQuery = useQuery({
    queryKey: ['settings'],
    queryFn: fetchSettings,
  });
  const settings = settingsQuery.data?.settings;

  useEffect(() => {
    if (!settings) return;
    form.setFieldsValue({
      ...settings,
      refresh_interval_days: Number(settings.refresh_interval_days || 30),
      refresh_delay_seconds: Number(settings.refresh_delay_seconds || 5),
      polling_interval: Number(settings.polling_interval || 10),
      polling_count: Number(settings.polling_count ?? 5),
      telegram_poll_interval: Number(settings.telegram_poll_interval || 600),
      login_password: undefined,
      login_password_confirm: undefined,
    });
    setDirty(false);
  }, [form, settings]);

  const confirmDiscard = useCallback(
    ({ proceed, stay }: { proceed: () => void; stay: () => void }) => {
      modal.confirm({
        title: '离开设置页？',
        content: '尚未保存的更改会丢失。',
        okText: '离开',
        cancelText: '继续编辑',
        onOk: proceed,
        onCancel: stay,
      });
    },
    [modal],
  );
  useUnsavedChangesGuard(dirty, confirmDiscard);

  const save = async (values: SettingsForm) => {
    if (
      values.login_password &&
      values.login_password !== values.login_password_confirm
    ) {
      message.error('两次输入的新密码不一致');
      return;
    }

    setSaving(true);
    try {
      if (values.enable_scheduled_refresh && values.use_cron_schedule) {
        const validation = await validateCron(values.refresh_cron || '');
        if (!validation.success) {
          message.error(pickSettingsError(validation, 'Cron 表达式无效'));
          return;
        }
      }

      const payload: Record<string, unknown> = { ...values };
      delete payload.login_password_confirm;
      if (!values.login_password) delete payload.login_password;

      const result = await updateSettings(payload);
      if (!result.success) {
        message.error(pickSettingsError(result, '保存失败'));
        return;
      }
      setDirty(false);
      form.setFieldsValue({
        login_password: undefined,
        login_password_confirm: undefined,
      });
      await queryClient.invalidateQueries({ queryKey: ['settings'] });
      message.success('设置已保存');
    } catch (error: any) {
      message.error(pickSettingsError(error?.data || error, '保存失败'));
    } finally {
      setSaving(false);
    }
  };

  const runTest = async (
    key: 'email' | 'telegram' | 'webhook',
    action: () => Promise<{ success: boolean; message?: string; error?: any }>,
  ) => {
    setTesting(key);
    try {
      const result = await action();
      if (!result.success) {
        message.error(pickSettingsError(result, '测试失败'));
        return;
      }
      message.success(result.message || '测试成功');
    } catch (error: any) {
      message.error(pickSettingsError(error?.data || error, '测试失败'));
    } finally {
      setTesting(undefined);
    }
  };

  return (
    <PageContainer
      title="设置"
      content="只保留收件、刷新和通知所需的核心配置。主题可在右上角切换。"
      extra={[
        <Button
          key="reset"
          icon={<ReloadOutlined />}
          disabled={!dirty}
          onClick={() => {
            form.resetFields();
            if (settings) form.setFieldsValue(settings);
            setDirty(false);
          }}
        >
          撤销更改
        </Button>,
        <Button
          key="save"
          type="primary"
          icon={<SaveOutlined />}
          loading={saving}
          onClick={() => form.submit()}
        >
          保存
        </Button>,
      ]}
    >
      {settingsQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message="设置加载失败"
          action={
            <Button size="small" onClick={() => settingsQuery.refetch()}>
              重试
            </Button>
          }
          style={{ marginBottom: 16 }}
        />
      ) : null}

      <Form<SettingsForm>
        form={form}
        layout="vertical"
        disabled={settingsQuery.isLoading}
        onFinish={save}
        onValuesChange={() => setDirty(true)}
      >
        <Row gutter={[16, 16]}>
          <Col xs={24} xl={12}>
            <ProCard
              className="maildeck-settings-card"
              title="邮件刷新"
              subTitle="控制邮箱列表自动刷新与 Microsoft Token 续期"
              ghost={false}
            >
              <Form.Item
                name="enable_auto_polling"
                label="自动轮询收件箱"
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
              <Form.Item noStyle shouldUpdate>
                {({ getFieldValue }) => (
                  <Row gutter={12}>
                    <Col xs={24} sm={12}>
                      <Form.Item
                        name="polling_interval"
                        label="轮询间隔（秒）"
                        rules={[{ required: true }]}
                      >
                        <InputNumber
                          min={POLLING_INTERVAL_MIN}
                          max={POLLING_INTERVAL_MAX}
                          disabled={!getFieldValue('enable_auto_polling')}
                          style={{ width: '100%' }}
                        />
                      </Form.Item>
                    </Col>
                    <Col xs={24} sm={12}>
                      <Form.Item
                        name="polling_count"
                        label="轮询次数（0 为持续）"
                        rules={[{ required: true }]}
                      >
                        <InputNumber
                          min={POLLING_COUNT_MIN}
                          max={POLLING_COUNT_MAX}
                          disabled={!getFieldValue('enable_auto_polling')}
                          style={{ width: '100%' }}
                        />
                      </Form.Item>
                    </Col>
                  </Row>
                )}
              </Form.Item>

              <Form.Item
                name="enable_scheduled_refresh"
                label="定时刷新 Microsoft Token"
                valuePropName="checked"
              >
                <Switch />
              </Form.Item>
              <Form.Item noStyle shouldUpdate>
                {({ getFieldValue }) => {
                  const enabled = getFieldValue('enable_scheduled_refresh');
                  const useCron = getFieldValue('use_cron_schedule');
                  return (
                    <>
                      <Form.Item
                        name="use_cron_schedule"
                        label="使用 Cron 计划"
                        valuePropName="checked"
                      >
                        <Switch disabled={!enabled} />
                      </Form.Item>
                      {useCron ? (
                        <Form.Item
                          name="refresh_cron"
                          label="Cron 表达式"
                          rules={[{ required: enabled }]}
                          extra="例如：0 2 * * *（每天 02:00）"
                        >
                          <Input disabled={!enabled} placeholder="0 2 * * *" />
                        </Form.Item>
                      ) : (
                        <Form.Item
                          name="refresh_interval_days"
                          label="刷新间隔（天）"
                          rules={[{ required: enabled }]}
                        >
                          <InputNumber
                            min={1}
                            max={365}
                            disabled={!enabled}
                            style={{ width: '100%' }}
                          />
                        </Form.Item>
                      )}
                      <Form.Item
                        name="refresh_delay_seconds"
                        label="账号间隔（秒）"
                        rules={[{ required: enabled }]}
                      >
                        <InputNumber
                          min={0}
                          max={300}
                          disabled={!enabled}
                          style={{ width: '100%' }}
                        />
                      </Form.Item>
                    </>
                  );
                }}
              </Form.Item>
            </ProCard>
          </Col>

          <Col xs={24} xl={12}>
            <ProCard
              className="maildeck-settings-card"
              title="登录安全"
              subTitle="凭据由服务端加密或哈希保存，页面不会回显明文"
              ghost={false}
            >
              <Alert
                type="info"
                showIcon
                message={
                  settings?.login_password_set
                    ? '当前已设置登录密码'
                    : '当前尚未设置登录密码'
                }
                style={{ marginBottom: 16 }}
              />
              <Form.Item
                name="login_password"
                label="新登录密码"
                rules={[{ min: 8, message: '密码至少 8 位' }]}
                extra={
                  settings?.allow_login_password_change === false
                    ? '服务器已禁止从网页修改登录密码'
                    : '留空表示不修改'
                }
              >
                <Input.Password
                  prefix={<LockOutlined />}
                  autoComplete="new-password"
                  disabled={settings?.allow_login_password_change === false}
                />
              </Form.Item>
              <Form.Item
                name="login_password_confirm"
                label="确认新密码"
                dependencies={['login_password']}
                rules={[
                  ({ getFieldValue }) => ({
                    validator(_, value) {
                      if (!value || value === getFieldValue('login_password')) {
                        return Promise.resolve();
                      }
                      return Promise.reject(new Error('两次输入的密码不一致'));
                    },
                  }),
                ]}
              >
                <Input.Password
                  prefix={<LockOutlined />}
                  autoComplete="new-password"
                  disabled={settings?.allow_login_password_change === false}
                />
              </Form.Item>
            </ProCard>
          </Col>

          <Col xs={24}>
            <ProCard
              className="maildeck-settings-card"
              title="通知"
              subTitle="按需启用；测试按钮使用已保存的配置"
              ghost={false}
            >
              <Row gutter={[24, 8]}>
                <Col xs={24} lg={8}>
                  <Typography.Title level={5}>
                    <BellOutlined /> 邮件通知
                  </Typography.Title>
                  <Form.Item
                    name="email_notification_enabled"
                    label="启用"
                    valuePropName="checked"
                  >
                    <Switch />
                  </Form.Item>
                  <Form.Item
                    name="email_notification_recipient"
                    label="接收邮箱"
                    rules={[{ type: 'email', message: '邮箱格式不正确' }]}
                  >
                    <Input inputMode="email" placeholder="you@example.com" />
                  </Form.Item>
                  <Button
                    onClick={() => runTest('email', testEmailNotification)}
                    loading={testing === 'email'}
                  >
                    测试邮件通知
                  </Button>
                </Col>

                <Col xs={24} lg={8}>
                  <Typography.Title level={5}>Telegram</Typography.Title>
                  <Form.Item name="telegram_bot_token" label="Bot Token">
                    <Input.Password placeholder="留空或保留掩码表示不修改" />
                  </Form.Item>
                  <Form.Item name="telegram_chat_id" label="Chat ID">
                    <Input />
                  </Form.Item>
                  <Row gutter={8}>
                    <Col span={12}>
                      <Form.Item
                        name="telegram_poll_interval"
                        label="检查间隔（秒）"
                      >
                        <InputNumber
                          min={10}
                          max={86400}
                          style={{ width: '100%' }}
                        />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="telegram_proxy_url" label="代理（可选）">
                        <Input placeholder="http://..." />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Button
                    onClick={() => runTest('telegram', testTelegram)}
                    loading={testing === 'telegram'}
                  >
                    测试 Telegram
                  </Button>
                </Col>

                <Col xs={24} lg={8}>
                  <Typography.Title level={5}>Webhook</Typography.Title>
                  <Form.Item
                    name="webhook_notification_enabled"
                    label="启用"
                    valuePropName="checked"
                  >
                    <Switch />
                  </Form.Item>
                  <Form.Item name="webhook_notification_url" label="URL">
                    <Input inputMode="url" placeholder="https://..." />
                  </Form.Item>
                  <Form.Item
                    name="webhook_notification_token"
                    label="Token（可选）"
                  >
                    <Input.Password placeholder="留空或保留掩码表示不修改" />
                  </Form.Item>
                  <Button
                    onClick={() => runTest('webhook', testWebhook)}
                    loading={testing === 'webhook'}
                  >
                    测试 Webhook
                  </Button>
                </Col>
              </Row>
            </ProCard>
          </Col>
        </Row>

        <Space style={{ marginTop: 16 }}>
          <Button
            type="primary"
            icon={<SaveOutlined />}
            htmlType="submit"
            loading={saving}
          >
            保存设置
          </Button>
          <Typography.Text type="secondary">
            <SyncOutlined spin={saving} /> {dirty ? '有未保存更改' : '已同步'}
          </Typography.Text>
        </Space>
      </Form>
    </PageContainer>
  );
};

export default SettingsPage;
