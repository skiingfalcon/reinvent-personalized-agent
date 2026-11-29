/* Runtime app config. In a deployed environment this file is OVERWRITTEN by the
   CDK at deploy time with the real stack outputs (API URL, Cognito ids). This
   committed default keeps local dev / `vite build` from 404-ing on /config.js;
   empty values make config.js fall back to VITE_* env vars or defaults. */
window.__APP_CONFIG__ = {
  apiUrl: "",
  wsUrl: "",
  region: "ap-southeast-2",
  userPoolId: "",
  userPoolClientId: ""
};
