module.exports = ({ config }) =>
  process.env.MYDOC_CARE_WEB === '1'
    ? { ...config, experiments: { ...config.experiments, baseUrl: '/care' } }
    : config;
