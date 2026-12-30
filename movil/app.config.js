// app.json es la configuración de siempre (producción). Con APP_VARIANT=preproduccion (perfil «preproduccion» de
// eas.json) sale otra app en el móvil, «Usmea pre», que no sustituye a la de la tienda y habla con la API de pruebas.
const PRE = process.env.APP_VARIANT === 'preproduccion';

// Clave de Google Maps para Android (en iPhone los mapas son de Apple y no la necesitan). Va en las variables de
// entorno de EAS, no en git (repo público). Sin ella Android cierra la app al pintar un mapa, así que la build de
// Android se para aquí antes que salir rota. Tiene que ir por el plugin: android.config.googleMaps.apiKey lo borra él.
const CLAVE_MAPAS = process.env.GOOGLE_MAPS_ANDROID_KEY;
if (process.env.EAS_BUILD_PLATFORM === 'android' && !/^[\w.-]{30,}$/.test(CLAVE_MAPAS ?? '')) {
  throw new Error('Falta GOOGLE_MAPS_ANDROID_KEY (o no es una clave completa) en las variables de entorno de EAS: los mapas cerrarían la app en Android.');
}

// Sin R8 en Android: con Expo 58 borra el constructor de WorkDatabase_Impl (WorkManager, que trae react-native-maps) y
// la app se cierra al arrancar, antes de React Native (react-native-maps#6044). La app pesa algo más; se puede volver a
// activar cuando lo arreglen, probando antes una build de release en un móvil (en Expo Go no se nota).
const SIN_R8 = ['expo-build-properties', { android: { enableMinifyInReleaseBuilds: false } }];

// Firebase (avisos push en Android). google-services.json no está en git (repo público) pero sí sube a EAS; solo
// trae com.usmea.app, así que «Usmea pre» va sin push: añadirla en Firebase, volver a bajarlo y ponérselo también.
export default ({ config }) => {
  const plugins = [...config.plugins, ['react-native-maps', { androidGoogleMapsApiKey: CLAVE_MAPAS }], SIN_R8];
  return PRE
    ? {
        ...config,
        name: 'Usmea pre',
        scheme: 'usmea-pre',
        plugins,
        ios: { ...config.ios, bundleIdentifier: 'com.usmea.app.pre' },
        android: { ...config.android, package: 'com.usmea.app.pre' },
      }
    : { ...config, plugins, android: { ...config.android, googleServicesFile: './google-services.json' } };
};
