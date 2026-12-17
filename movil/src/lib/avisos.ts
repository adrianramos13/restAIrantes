// Notificaciones push (Expo Push): con sesión, la app pide permiso, registra el token de este móvil en la API
// (POST /dispositivos) al abrirse y al volver a primer plano —así la API sabe también cuándo entró por última vez— y,
// al tocar un aviso, abre su pantalla (data.ruta). Los avisos los mandan la API (solicitud de amistad) y
// obtener_datos/notificaciones.py (24 h, lunes, 2 semanas sin entrar).
import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';
import { Href, router } from 'expo-router';
import { useEffect } from 'react';
import { AppState, Platform } from 'react-native';

import { api } from './api';

const CADA_MS = 30 * 60 * 1000;   // con volver a registrarse cada media hora basta para «visto hoy»

// Con la app abierta, el aviso también se ve arriba (como WhatsApp), con sonido.
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false,
  }),
});

let token: string | null = null;
let registradoEn = 0;

async function pedirToken(): Promise<string | null> {
  if (Platform.OS === 'web' || !Device.isDevice) return null;   // el simulador no recibe push
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync('avisos', {
      name: 'Avisos', importance: AndroidImportance.HIGH, lightColor: '#D0141A',
    });
  }
  let { status } = await Notifications.getPermissionsAsync();
  if (status !== 'granted') ({ status } = await Notifications.requestPermissionsAsync());
  if (status !== 'granted') return null;
  const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
  return (await Notifications.getExpoPushTokenAsync({ projectId })).data;
}

/** Registra este móvil para la cuenta con sesión. Sin permiso o sin red, no pasa nada: la app sigue igual. */
export async function registrarMovil(forzar = false): Promise<void> {
  if (!forzar && Date.now() - registradoEn < CADA_MS) return;
  try {
    token = token ?? (await pedirToken());
    if (!token) return;
    await api('POST', '/dispositivos', { token, plataforma: Platform.OS });
    registradoEn = Date.now();
  } catch {
    // sin avisos en este móvil; se reintenta la próxima vez que se abra
  }
}

/** Al cerrar sesión: este móvil deja de recibir los avisos de esa cuenta. Antes de borrar la sesión (necesita el token). */
export async function olvidarMovil(): Promise<void> {
  if (!token) return;
  try {
    await api('POST', '/dispositivos/quitar', { token });
  } catch {
    // si falla, el siguiente que entre en este móvil se queda el token (guardar_dispositivo lo reasigna)
  }
  registradoEn = 0;
}

/** En la raíz de la app, con `activo` = hay sesión y la navegación ya está montada. */
export function useAvisos(activo: boolean): void {
  const respuesta = Notifications.useLastNotificationResponse();

  useEffect(() => {
    if (!activo) return;
    registrarMovil(true);
    const sub = AppState.addEventListener('change', (estado) => {
      if (estado === 'active') registrarMovil();
    });
    return () => sub.remove();
  }, [activo]);

  useEffect(() => {
    const ruta = respuesta?.notification.request.content.data?.ruta;
    if (activo && typeof ruta === 'string' && respuesta?.actionIdentifier === Notifications.DEFAULT_ACTION_IDENTIFIER) {
      router.push(ruta as Href);
    }
  }, [respuesta, activo]);
}
