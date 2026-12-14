const fs = require('node:fs');

module.exports = ({ config }) => {
  if (process.env.MYDOC_CARE_WEB === '1') {
    return { ...config, experiments: { ...config.experiments, baseUrl: '/care' } };
  }
  const preview = process.env.MYDOC_ANDROID_PREVIEW === '1';
  const android = { ...config.android };
  if (preview) {
    android.package = 'kz.mydoc.app.preview';
    android.versionCode = 2;
  }
  // EAS file variable, or a temporary client configuration from GitHub Actions.
  const file = process.env.GOOGLE_SERVICES_JSON;
  if (file) {
    const services = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (services.private_key || !services.client?.some(
      item => item.client_info?.android_client_info?.package_name === android.package,
    )) {
      throw new Error('Expected Firebase Android client for ' + android.package);
    }
    android.googleServicesFile = file;
  }
  return {
    ...config,
    android,
    extra: { ...config.extra, androidPush: Boolean(file) },
    ...(preview && {
      name: 'MyDoc Preview',
      scheme: 'mydoc-preview',
      updates: { enabled: false },
    }),
  };
};
