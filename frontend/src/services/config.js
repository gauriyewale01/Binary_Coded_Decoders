const env = import.meta.env || {};
const num = (v, d) => (Number.isFinite(parseFloat(v)) ? parseFloat(v) : d);

export const config = {
  apiBaseUrl: (env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/+$/, ''),
  dataMode: 'api',
  authMode: env.VITE_AUTH_MODE === 'cognito' ? 'cognito' : (env.VITE_AUTH_MODE === 'local-browser' ? 'local-browser' : 'server'),
  imageUpload: env.VITE_ENABLE_IMAGE_UPLOAD === 'true',
  mapStyleUrl: env.VITE_MAP_STYLE_URL || '',
  mapCenter: [num(env.VITE_MAP_DEFAULT_LNG, 73.8567), num(env.VITE_MAP_DEFAULT_LAT, 18.5204)],
  mapZoom: num(env.VITE_MAP_DEFAULT_ZOOM, 11),
  cognito: {
    region: env.VITE_COGNITO_REGION || '',
    userPoolId: env.VITE_COGNITO_USER_POOL_ID || '',
    clientId: env.VITE_COGNITO_CLIENT_ID || '',
  },
};
