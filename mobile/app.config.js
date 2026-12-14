module.exports = ({ config }) => {
  if (process.env.MYDOC_CARE_WEB === '1') {
    return { ...config, experiments: { ...config.experiments, baseUrl: '/care' } };
  }
  if (process.env.MYDOC_ANDROID_PREVIEW !== '1') return config;
  // Keep the test build separate from installed builds and their saved sessions.
  return {
    ...config,
    name: 'MyDoc Preview',
    scheme: 'mydoc-preview',
    android: { ...config.android, package: 'kz.mydoc.app.preview', versionCode: 2 },
    updates: { enabled: false },
  };
};
