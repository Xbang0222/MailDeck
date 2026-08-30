import { LockOutlined } from '@ant-design/icons';
import { LoginForm, ProFormText } from '@ant-design/pro-components';
import {
  FormattedMessage,
  Helmet,
  useIntl,
  useModel,
} from '@umijs/max';
import { Alert, App, theme as antdTheme, ConfigProvider } from 'antd';
import { createStyles } from 'antd-style';
import React, { startTransition, useEffect, useState } from 'react';
import { Footer } from '@/components';
import ThemeToggle, {
  type AppNavTheme,
  persistNavTheme,
  syncThemeDocumentAssets,
} from '@/components/RightContent/ThemeToggle';
import { login } from '@/services/outlook/auth';
import { getSafeRedirectUrl } from '@/utils/authRedirect';
import Settings from '../../../../config/defaultSettings';

const useStyles = createStyles(() => {
  return {
    topActions: {
      position: 'fixed',
      zIndex: 1,
      top: 16,
      right: 16,
      display: 'flex',
      alignItems: 'center',
      gap: 4,
    },
    container: {
      display: 'flex',
      flexDirection: 'column',
      minHeight: '100vh',
      overflow: 'auto',
    },
    formWrap: {
      display: 'flex',
      flex: 1,
      alignItems: 'center',
      justifyContent: 'center',
      padding: '72px 20px 32px',
    },
  };
});

const LoginMessage: React.FC<{ content: string }> = ({ content }) => {
  return (
    <Alert style={{ marginBottom: 24 }} title={content} type="error" showIcon />
  );
};

const Login: React.FC = () => {
  const [errorMessage, setErrorMessage] = useState<string>('');
  const { initialState, setInitialState } = useModel('@@initialState');
  const { styles } = useStyles();
  const { message } = App.useApp();
  const intl = useIntl();
  const navTheme = (initialState?.settings?.navTheme || 'light') as AppNavTheme;
  const isDark = navTheme === 'realDark';

  useEffect(() => {
    syncThemeDocumentAssets(navTheme);
  }, [navTheme]);

  const onThemeChange = (theme: AppNavTheme) => {
    persistNavTheme(theme);
    syncThemeDocumentAssets(theme);
    setInitialState((state) => ({
      ...state,
      settings: { ...state?.settings, navTheme: theme },
    }));
  };

  const fetchUserInfo = async () => {
    const userInfo = await initialState?.fetchUserInfo?.();
    if (userInfo) {
      startTransition(() => {
        setInitialState((s) => ({
          ...s,
          currentUser: userInfo,
        }));
      });
    }
  };

  const handleSubmit = async (values: { password?: string }) => {
    setErrorMessage('');
    try {
      const msg = await login({
        password: values.password,
        type: 'account',
      });
      if (msg.status === 'ok' || msg.success) {
        message.success(
          intl.formatMessage({
            id: 'pages.login.success',
            defaultMessage: '登录成功！',
          }),
        );
        await fetchUserInfo();
        const urlParams = new URL(window.location.href).searchParams;
        const redirectUrl = getSafeRedirectUrl(
          urlParams.get('redirect'),
          window.location.origin,
        );
        window.location.href = redirectUrl;
        return;
      }

      const backendMsg =
        (typeof msg.error === 'object' &&
          (msg.error?.message || msg.error?.message_en)) ||
        msg.message ||
        intl.formatMessage({
          id: 'pages.login.failure',
          defaultMessage: '登录失败，请重试！',
        });
      setErrorMessage(String(backendMsg));
    } catch (error: any) {
      const data = error?.response?.data;
      const backendMsg =
        (data?.error && typeof data.error === 'object' && data.error.message) ||
        data?.error ||
        data?.message ||
        intl.formatMessage({
          id: 'pages.login.failure',
          defaultMessage: '登录失败，请重试！',
        });
      setErrorMessage(String(backendMsg));
      message.error(String(backendMsg));
    }
  };

  return (
    <ConfigProvider
      theme={{
        algorithm: isDark
          ? antdTheme.darkAlgorithm
          : antdTheme.defaultAlgorithm,
        token: { colorPrimary: '#2563EB' },
      }}
    >
      <div
        className={styles.container}
        style={{
          backgroundColor: isDark ? '#020617' : '#F8FAFC',
          backgroundImage: isDark
            ? 'radial-gradient(circle at 18% 18%, rgba(34, 211, 238, 0.12) 0, transparent 38%), radial-gradient(circle at 82% 76%, rgba(37, 99, 235, 0.16) 0, transparent 36%)'
            : 'radial-gradient(circle at 18% 18%, rgba(37, 99, 235, 0.10) 0, transparent 38%), radial-gradient(circle at 82% 76%, rgba(34, 211, 238, 0.12) 0, transparent 36%)',
        }}
      >
        <Helmet>
          <title>
            {intl.formatMessage({
              id: 'menu.login',
              defaultMessage: '登录页',
            })}
            {Settings.title && ` - ${Settings.title}`}
          </title>
        </Helmet>
        <div className={styles.topActions}>
          <ThemeToggle navTheme={navTheme} onChange={onThemeChange} />
        </div>
        <div className={styles.formWrap}>
          <LoginForm
            contentStyle={{
              minWidth: 280,
              maxWidth: '75vw',
            }}
            logo={
              <img
                alt="MailDeck"
                src={isDark ? '/logo-dark.svg' : '/logo-light.svg'}
              />
            }
            title={
              <span style={{ color: isDark ? '#F8FAFC' : '#0F172A' }}>
                MailDeck
              </span>
            }
            subTitle={
              <span style={{ color: isDark ? '#CBD5E1' : '#475569' }}>
                微软邮箱导入、搜索与收件管理
              </span>
            }
            submitter={{
              searchConfig: {
                submitText: intl.formatMessage({
                  id: 'pages.login.submit',
                  defaultMessage: '登录',
                }),
              },
            }}
            onFinish={async (values) => {
              await handleSubmit(values as { password?: string });
            }}
          >
            {errorMessage ? <LoginMessage content={errorMessage} /> : null}
            <ProFormText.Password
              name="password"
              fieldProps={{
                size: 'large',
                prefix: <LockOutlined />,
                autoFocus: true,
              }}
              placeholder={intl.formatMessage({
                id: 'pages.login.password.placeholder',
                defaultMessage: '请输入登录密码',
              })}
              rules={[
                {
                  required: true,
                  message: (
                    <FormattedMessage
                      id="pages.login.password.required"
                      defaultMessage="请输入密码！"
                    />
                  ),
                },
              ]}
            />
          </LoginForm>
        </div>
        <Footer />
      </div>
    </ConfigProvider>
  );
};

export default Login;
