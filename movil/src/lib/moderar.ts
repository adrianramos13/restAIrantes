// Denunciar y bloquear a otra persona (lo exige Apple a las apps con reseñas de usuarios), con los avisos del
// sistema: sin pantallas nuevas. A quién se dice por su @alias (su perfil) o por una de sus reseñas (id de la visita).
import { Alert, Platform } from 'react-native';

import { api, mensaje } from '@/lib/api';

export interface Quien {
  alias?: string | null;
  visita?: number | null;
}

const MOTIVOS: [string, string][] = [
  ['ofensivo', 'Ofensivo o de odio'], ['acoso', 'Acoso'], ['spam', 'Spam o publicidad'],
  ['falso', 'Información falsa'], ['otro', 'Otro motivo'],
];   // = datos.MOTIVOS_DENUNCIA
// ponytail: en Android un Alert solo enseña 3 botones; allí salen los 3 motivos más comunes (pasar a una hoja
// propia antes de publicar en Android).
const EN_ANDROID = ['ofensivo', 'spam', 'otro'];
const REVISION = 'Gracias. Lo revisaremos en menos de 24 horas.';

const cuerpo = (q: Quien) => (q.visita ? { visita: q.visita } : { alias: q.alias });

async function enviar(ruta: string, datos: object, aviso: string, alHecho?: () => void): Promise<void> {
  try {
    await api('POST', ruta, datos);
    Alert.alert(aviso);
    alHecho?.();
  } catch (e) {
    Alert.alert('No se ha podido', mensaje(e));
  }
}

export function bloquear(q: Quien, nombre: string, alBloquear?: () => void): void {
  Alert.alert(`¿Bloquear a ${nombre}?`,
    'Dejaréis de ver vuestras reseñas y perfiles, y si sois amigos dejaréis de serlo. Puedes desbloquearle en Ajustes.', [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Bloquear', style: 'destructive', onPress: () => enviar('/bloqueos', cuerpo(q), `Has bloqueado a ${nombre}.`, alBloquear) },
    ]);
}

export function denunciar(q: Quien, nombre: string, alBloquear?: () => void): void {
  const motivos = MOTIVOS.filter(([m]) => Platform.OS !== 'android' || EN_ANDROID.includes(m));
  const despues = (motivo: string) => Alert.alert(`¿Quieres bloquear también a ${nombre}?`, undefined, [
    { text: 'Cancelar', style: 'cancel' },
    { text: 'Solo denunciar', onPress: () => enviar('/denuncias', { ...cuerpo(q), motivo }, REVISION) },
    { text: 'Denunciar y bloquear', style: 'destructive',
      onPress: () => enviar('/denuncias', { ...cuerpo(q), motivo, bloquear: true }, REVISION, alBloquear) },
  ]);
  Alert.alert('¿Por qué lo denuncias?', 'Lo revisaremos en menos de 24 horas.', [
    ...motivos.map(([motivo, texto]) => ({ text: texto, onPress: () => despues(motivo) })),
    ...(Platform.OS === 'android' ? [] : [{ text: 'Cancelar', style: 'cancel' as const }]),
  ], { cancelable: true });
}

/** El «•••» de una reseña o de un perfil: denunciar o bloquear. */
export function opcionesPersona(q: Quien, nombre: string, alBloquear?: () => void): void {
  Alert.alert(nombre, undefined, [
    { text: 'Denunciar', onPress: () => denunciar(q, nombre, alBloquear) },
    { text: 'Bloquear', style: 'destructive', onPress: () => bloquear(q, nombre, alBloquear) },
    { text: 'Cancelar', style: 'cancel' },
  ]);
}
