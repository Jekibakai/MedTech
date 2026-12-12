const { mkdir, writeFile } = require('node:fs/promises');
const { isIPv4 } = require('node:net');
const path = require('node:path');
const { AndroidConfig, withAndroidManifest } = require('expo/config-plugins');

// Только локальное демо на вымышленных данных. Обычные сборки остаются с HTTPS.
module.exports = function withLocalGateway(config) {
  if (process.env.MYDOC_LOCAL_ANDROID !== '1') return config;
  const url = new URL(process.env.EXPO_PUBLIC_API_URL);
  const host = url.hostname;
  if (process.env.EAS_BUILD || process.env.EXPO_PUBLIC_PATIENT_DEMO !== '1' ||
      url.protocol !== 'http:' || url.origin !== process.env.EXPO_PUBLIC_API_URL ||
      !isIPv4(host) || !/^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host)) {
    throw new Error('Локальный APK требует деморежим и HTTP-адрес частной сети без пути.');
  }
  return withAndroidManifest(config, async mod => {
    const app = AndroidConfig.Manifest.getMainApplicationOrThrow(mod.modResults);
    app.$['android:networkSecurityConfig'] = '@xml/mydoc_local_network';
    const dir = path.join(mod.modRequest.platformProjectRoot, 'app/src/main/res/xml');
    await mkdir(dir, { recursive: true });
    await writeFile(path.join(dir, 'mydoc_local_network.xml'), `<network-security-config>
  <base-config cleartextTrafficPermitted="false" />
  <domain-config cleartextTrafficPermitted="true">
    <domain includeSubdomains="false">${host}</domain>
  </domain-config>
</network-security-config>
`);
    return mod;
  });
};
