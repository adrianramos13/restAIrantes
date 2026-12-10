// Compartir por WhatsApp (o lo que elija el usuario en el menú del móvil): tu perfil o un restaurante.
// WhatsApp solo hace pulsables los enlaces http(s), así que se comparte la página /abrir/… de la API, que manda a la
// app (usmea://…; en Expo Go, exp://…/--/…, que solo va con el PC de desarrollo en la misma wifi).
// ponytail: con la API publicada en https, estos enlaces valdrán para todos; sin la app instalada, aún no llevan a la tienda.
import * as Linking from 'expo-linking';
import { Share } from 'react-native';

import { BASE } from '@/lib/api';

/** Enlace pulsable (http) que abre esa pantalla de la app. */
function enlace(ruta: 'restaurante' | 'persona', valor: string | number): string {
  return `${BASE}/abrir/${ruta}/${valor}?app=${encodeURIComponent(Linking.createURL(`/${ruta}/${valor}`))}`;
}

export function compartirPerfil(alias: string): Promise<unknown> {
  return Share.share({ message: `¡Añádeme en Usmea! Soy @${alias}: ${enlace('persona', alias)}` });
}

export function compartirRestaurante(id: number, nombre: string): Promise<unknown> {
  // solo la ficha: el enlace con coordenadas no caía en el sitio exacto; desde la ficha está el botón de Google Maps
  return Share.share({ message: `¿Vamos a ${nombre}? Míralo en Usmea: ${enlace('restaurante', id)}` });
}
