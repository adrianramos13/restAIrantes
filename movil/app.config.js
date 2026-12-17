// app.json es la configuración de siempre (producción). Con APP_VARIANT=preproduccion (perfil «preproduccion» de
// eas.json) sale otra app en el móvil, «Usmea pre», que no sustituye a la de la tienda y habla con la API de pruebas.
const PRE = process.env.APP_VARIANT === 'preproduccion';

export default ({ config }) =>
  PRE
    ? {
        ...config,
        name: 'Usmea pre',
        scheme: 'usmea-pre',
        ios: { ...config.ios, bundleIdentifier: 'com.usmea.app.pre' },
        android: { ...config.android, package: 'com.usmea.app.pre' },
      }
    : config;
