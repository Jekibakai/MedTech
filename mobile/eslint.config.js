// https://docs.expo.dev/guides/using-eslint/
const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');

module.exports = defineConfig([
  expoConfig,
  {
    ignores: ['dist/*'],
  },
  {
    // Экраны сопровождения перенесены из прежнего приложения без React Compiler: загрузка в useEffect
    // там намеренная. Предупреждение оставлено видимым, переписывать — отдельной задачей.
    files: ['src/followup/**'],
    rules: { 'react-hooks/set-state-in-effect': 'warn' },
  },
]);
