module.exports = function (api) {
  api.cache(true);
  return {
    presets: ['babel-preset-expo'],
    // [v2] Se quitó el plugin de react-native-reanimated: la librería no se usaba (0 imports) y se retiró en SDK 54.
  };
};
