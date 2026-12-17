// «Food match», copia de deslizar.pantalla + componentes/deslizar.*: «Volver», el título y la explicación; la pila de
// tarjetas con la foto cuadrada (fotos que se pasan tocando, con sus rayitas; debajo nombre, «📍 localidad», datos
// y el porqué; un mapa pequeño en la esquina que se amplía), arrastrar a la derecha (♥, entra en tu lista) o a la
// izquierda (✕, no vuelve a salir) con los sellos «ME GUSTA» / «PASO», y al dar «me gusta», «✓ Añadido a tu lista»
// con los amigos que también lo tienen.
import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useEffect, useLayoutEffect, useState } from 'react';
import {
  Animated, Modal, PanResponder, PixelRatio, Pressable, StyleSheet, Text, View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Icono } from '@/components/icono';
import MapView, { Marker } from '@/components/mapa';
import { Boton, Cargando, Info, Texto } from '@/components/ui';
import { api, CartaMatch, mensaje, Mazo } from '@/lib/api';
import { cogerMazo } from '@/lib/mazo';
import { LETRA, useColores } from '@/lib/tema';
import { olvidarVisitados } from '@/lib/visitados';

const UMBRAL_PX = 100;   // lo que hay que arrastrar para que cuente
const TOQUE_PX = 8;      // moverse menos al soltar = tocar la foto (pasa a la siguiente)
const ANADIDO_MS = 4000; // lo que dura «Añadido a tu lista»
const MAPA_MS = 400;     // el mapa pequeño se monta un poco después: montarlo a la vez que la tarjeta da tirones
const PRECARGAR = 4;     // tarjetas cuyas fotos se bajan antes de que salgan
const ZOOM_PEQUENO = 0.012;  // grados que abarca el mapa de la esquina: ~1 km, el barrio
const ZOOM_GRANDE = 0.005;   // ampliado: las calles de alrededor
// lado de la foto, en puntos, para que no se vea borrosa: las de la galería son de 800 px (fotos_galeria.LADO) y
// apaisadas 4:3, o sea 600 px de alto; se deja ampliar como mucho 1,5 veces en píxeles reales de la pantalla
const FOTO_LADO_CORTO_PX = 600;
const AMPLIAR_MAX = 1.5;
const LADO_MAX = (FOTO_LADO_CORTO_PX * AMPLIAR_MAX) / PixelRatio.get();
const INFO_ALTO = 150;   // sitio que se deja debajo de la foto para el nombre y los datos
const BOTONES_ALTO = 64 + 12;

const fotosDe = (t: CartaMatch) => (t.fotos.length ? t.fotos : t.foto ? [t.foto] : []);

/** app.tarjeta_deslizar: «Cocina · 20-30 € · ⭐ 4,5». */
function meta(t: CartaMatch): string {
  return [t.cocina, t.precio, t.nota !== null ? `⭐ ${t.nota.toFixed(1).replace('.', ',')}` : null]
    .filter((p) => p && p !== 'N/D').join(' · ');
}

interface CartaProps {
  carta: CartaMatch;
  arriba?: boolean;
  si?: Animated.AnimatedInterpolation<number>;
  no?: Animated.AnimatedInterpolation<number>;
  conMapa?: boolean;
}

/** .dz-tarjeta: la foto (tocar el tercio izquierdo = la anterior; el resto = la siguiente), las rayitas, el mapa y la info. */
function Carta({ carta: r, arriba = false, si, no, conMapa = true }: CartaProps) {
  const c = useColores();
  const fotos = fotosDe(r);
  const [actual, setActual] = useState(0);
  const [mapaGrande, setMapaGrande] = useState(false);
  const [mapaListo, setMapaListo] = useState(false);
  const [ancho, setAncho] = useState(1);
  useEffect(() => {
    if (!arriba) return undefined;
    const t = setTimeout(() => setMapaListo(true), MAPA_MS);
    return () => clearTimeout(t);
  }, [arriba]);
  const hayMapa = conMapa && arriba && mapaListo && r.lat !== null && r.lon !== null;
  const delta = mapaGrande ? ZOOM_GRANDE : ZOOM_PEQUENO;
  const zonaMapa = { latitude: r.lat ?? 0, longitude: r.lon ?? 0, latitudeDelta: delta, longitudeDelta: delta };

  return (
    <View style={[estilos.tarjeta, { backgroundColor: c.fondo2, borderColor: c.borde }]} onLayout={(e) => setAncho(e.nativeEvent.layout.width)}>
      <View style={{ width: '100%', aspectRatio: 1 }}>
      {fotos.length ? (
        <Pressable style={StyleSheet.absoluteFill} accessibilityLabel={fotos.length > 1 ? `Foto ${actual + 1} de ${fotos.length}` : r.nombre}
          onPress={(e) => fotos.length > 1 && setActual((actual + (e.nativeEvent.locationX < ancho / 3 ? -1 : 1) + fotos.length) % fotos.length)}>
          <Image source={fotos[actual]} alt={`Foto de ${r.nombre}`} style={StyleSheet.absoluteFill} contentFit="cover" transition={120} />
        </Pressable>
      ) : (
        <View style={[StyleSheet.absoluteFill, { alignItems: 'center', justifyContent: 'center', backgroundColor: c.primario, opacity: 0.85 }]}>
          <Text style={{ fontFamily: LETRA.negrita, fontSize: 96, color: c.fondo }}>{(r.nombre.trim()[0] ?? '?').toUpperCase()}</Text>
        </View>
      )}
      {fotos.length > 1 && !mapaGrande ? (
        <View pointerEvents="none" style={estilos.barras}>
          {fotos.map((f, i) => <View key={f} style={[estilos.barra, { backgroundColor: i === actual ? '#FFFFFF' : 'rgba(255,255,255,0.45)' }]} />)}
        </View>
      ) : null}
      {hayMapa ? (
        <View style={mapaGrande ? [StyleSheet.absoluteFill, { zIndex: 2 }] : estilos.mapa}>
          {/* initialRegion además de region: en iOS, sin ella el mapa arranca enseñando toda la península */}
          <MapView style={{ flex: 1 }} scrollEnabled={mapaGrande} zoomEnabled={mapaGrande} pitchEnabled={false} rotateEnabled={false}
            initialRegion={zonaMapa} region={zonaMapa}>
            <Marker coordinate={{ latitude: r.lat as number, longitude: r.lon as number }} pinColor="#DC2626" />
          </MapView>
          {mapaGrande ? (
            <Pressable accessibilityRole="button" accessibilityLabel="Cerrar el mapa" onPress={() => setMapaGrande(false)} style={estilos.cerrarMapa}>
              <Text style={{ color: '#fff', fontFamily: LETRA.negrita, fontSize: 18 }}>✕</Text>
            </Pressable>
          ) : (
            <Pressable accessibilityRole="button" accessibilityLabel="Ver el mapa en grande" style={StyleSheet.absoluteFill}
              onPress={() => setMapaGrande(true)} />
          )}
        </View>
      ) : null}
      </View>
      <View pointerEvents="box-none" style={estilos.info}>
        <Text pointerEvents="none" style={[estilos.nombre, { color: c.texto }, arriba && estilos.conFicha]} numberOfLines={2}>{r.nombre}</Text>
        {arriba ? (
          <Pressable accessibilityRole="button" accessibilityLabel={`Ver la ficha de ${r.nombre}`} hitSlop={8}
            onPress={() => router.push({ pathname: '/restaurante/[id]', params: { id: String(r.id) } })}
            style={[estilos.verFicha, { borderColor: c.borde, backgroundColor: c.fondo }]}>
            <Icono nombre="info" tam={14} color={c.texto} />
            <Text style={[estilos.verFichaTexto, { color: c.texto }]}>Ver ficha</Text>
          </Pressable>
        ) : null}
        {r.localidad ? <Text style={[estilos.localidad, { color: c.texto }]}>{`📍 ${r.localidad}`}</Text> : null}
        {meta(r) ? <Text style={[estilos.meta, { color: c.textoSuave }]}>{meta(r)}</Text> : null}
        {r.motivo ? <Text style={[estilos.motivo, { color: c.texto, backgroundColor: c.fondo }]}>{r.motivo}</Text> : null}
      </View>
      {si && no ? (
        <>
          <Animated.Text pointerEvents="none" style={[estilos.sello, estilos.selloSi, { opacity: si }]}>ME GUSTA</Animated.Text>
          <Animated.Text pointerEvents="none" style={[estilos.sello, estilos.selloNo, { opacity: no }]}>PASO</Animated.Text>
        </>
      ) : null}
    </View>
  );
}

/** .dz-anadido: la tarjeta, «✓ Añadido a tu lista» y, si algún amigo también lo tiene, «Tienes el mismo gusto que». */
function Anadido({ carta, alCerrar }: { carta: CartaMatch; alCerrar: () => void }) {
  const c = useColores();
  const [tiempo] = useState(() => new Animated.Value(1));
  useEffect(() => {
    Animated.timing(tiempo, { toValue: 0, duration: ANADIDO_MS, useNativeDriver: true }).start();
    const t = setTimeout(alCerrar, ANADIDO_MS);
    return () => clearTimeout(t);
  }, [tiempo, alCerrar]);
  const gusto = carta.gusto;
  return (
    <Modal visible transparent animationType="fade" onRequestClose={alCerrar}>
      <Pressable accessibilityRole="button" accessibilityLabel="Añadido a tu lista. Cerrar" onPress={alCerrar}
        style={{ flex: 1, padding: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: 'rgba(0,0,0,0.6)' }}>
        <View style={{ width: '100%', maxWidth: 340, alignItems: 'center', gap: 12 }}>
          <View style={{ width: '100%', maxWidth: LADO_MAX }}>
            <Carta carta={carta} conMapa={false} />
          </View>
          <Text style={estilos.ok}>✓ Añadido a tu lista</Text>
          {gusto?.perfiles.length ? (
            <View style={[estilos.gusto, { backgroundColor: c.fondo }]}>
              <Text style={{ fontFamily: LETRA.negrita, fontSize: 15.75, color: c.texto, textAlign: 'center' }}>
                <Text style={{ color: '#E11D48' }}>❤</Text> Tienes el mismo gusto que
              </Text>
              <View style={{ flexDirection: 'row', justifyContent: 'center', alignItems: 'flex-start', gap: 16, marginTop: 10 }}>
                {gusto.perfiles.map((p) => (
                  <View key={p.nombre} style={{ alignItems: 'center', gap: 4, maxWidth: 88 }}>
                    <View style={[estilos.avatar, { backgroundColor: p.color, borderColor: c.fondo }]}>
                      <Text style={{ fontFamily: LETRA.negrita, fontSize: 24, color: '#fff' }}>{p.inicial}</Text>
                      {p.foto ? <Image source={p.foto} alt="" style={StyleSheet.absoluteFill} contentFit="cover" /> : null}
                    </View>
                    <Text style={{ fontFamily: LETRA.normal, fontSize: 12, color: c.texto }} numberOfLines={1}>{p.nombre}</Text>
                  </View>
                ))}
                {gusto.mas > 0 ? (
                  <View style={[estilos.avatar, { backgroundColor: c.fondo2, borderColor: c.fondo }]} accessibilityLabel={`y ${gusto.mas} más`}>
                    <Text style={{ fontFamily: LETRA.negrita, fontSize: 18, color: c.texto }}>{`+${gusto.mas}`}</Text>
                  </View>
                ) : null}
              </View>
            </View>
          ) : null}
          <Animated.View style={{ width: '60%', height: 4, borderRadius: 2, backgroundColor: 'rgba(255,255,255,0.85)', transform: [{ scaleX: tiempo }] }} />
        </View>
      </Pressable>
    </Modal>
  );
}

export default function FoodMatch() {
  const c = useColores();
  const zona = useSafeAreaInsets();
  const [cartas, setCartas] = useState<CartaMatch[] | null>(null);
  const [fin, setFin] = useState(false);
  const [conZona, setConZona] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [anadida, setAnadida] = useState<CartaMatch | null>(null);
  // ya deslizadas aunque la API aún no haya contestado: una respuesta que llega tarde no las vuelve a traer
  const [decididas] = useState(() => new Set<number>());
  const [pos] = useState(() => new Animated.Value(0));
  const [hueco, setHueco] = useState({ ancho: 0, alto: 0 });
  const lado = Math.max(0, Math.min(hueco.ancho, LADO_MAX, hueco.alto - BOTONES_ALTO - INFO_ALTO));

  function aplicar(m: Mazo) {
    setCartas(m.tarjetas.filter((t) => !decididas.has(t.id)));
    setFin(m.fin);
    setConZona(m.con_zona);
  }

  useEffect(() => {
    cogerMazo()
      .then((m) => { setCartas(m.tarjetas); setFin(m.fin); setConZona(m.con_zona); })   // al abrir aún no hay decididas
      .catch((e: unknown) => setError(mensaje(e)));
  }, []);

  // las fotos de las próximas tarjetas, ya bajadas cuando les toque
  const proximas = (cartas ?? []).slice(0, PRECARGAR).flatMap(fotosDe).join(' ');
  useEffect(() => { if (proximas) Image.prefetch(proximas.split(' ')); }, [proximas]);

  // la nueva de arriba (la que estaba debajo, sin volver a montarse) empieza en el centro, antes de pintarse
  const idArriba = cartas?.[0]?.id;
  useLayoutEffect(() => { pos.setValue(0); }, [idArriba, pos]);

  async function decidir(gusta: boolean) {
    const primera = cartas?.[0];
    if (!primera) return;
    decididas.add(primera.id);
    setCartas((antes) => (antes ?? []).filter((t) => t.id !== primera.id));
    if (gusta) setAnadida(primera);
    try {
      aplicar(await api<Mazo>('POST', '/deslizar', { id: primera.id, gusta }));
      if (gusta) olvidarVisitados();
    } catch {
      setError('No se ha podido guardar ahora mismo. Prueba en un momento.');
    }
  }

  function irse(gusta: boolean) {
    Animated.timing(pos, { toValue: gusta ? 600 : -600, duration: 250, useNativeDriver: true }).start(() => decidir(gusta));
  }

  const volver = () => Animated.spring(pos, { toValue: 0, useNativeDriver: true }).start();   // vuelve a su sitio
  const arrastre = PanResponder.create({
    onStartShouldSetPanResponder: () => false,
    onMoveShouldSetPanResponder: (_, g) => Math.abs(g.dx) > TOQUE_PX && Math.abs(g.dx) > Math.abs(g.dy),
    onPanResponderMove: (_, g) => pos.setValue(g.dx),
    onPanResponderTerminationRequest: () => false,   // una vez cogida, el scroll de la pantalla no se la lleva
    onPanResponderRelease: (_, g) => {
      if (Math.abs(g.dx) >= UMBRAL_PX) irse(g.dx > 0);
      else volver();
    },
    onPanResponderTerminate: volver,
  });
  const giro = pos.interpolate({ inputRange: [-180, 0, 180], outputRange: ['-10deg', '0deg', '10deg'] });
  const si = pos.interpolate({ inputRange: [0, UMBRAL_PX], outputRange: [0, 1], extrapolate: 'clamp' });
  const no = pos.interpolate({ inputRange: [-UMBRAL_PX, 0], outputRange: [1, 0], extrapolate: 'clamp' });

  const primera = cartas?.[0];
  const segunda = cartas?.[1];
  return (
    // toda la pantalla, como Tinder: arriba «Volver» y el título; la tarjeta ocupa todo el hueco; abajo ✕ y ♥
    <View style={{ flex: 1, backgroundColor: c.fondo, paddingTop: zona.top + 4, paddingBottom: zona.bottom + 8, paddingHorizontal: 12, gap: 10 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
        <Boton texto="Volver" tipo="texto" icono="arrow_back" ancho="contenido" alPulsar={() => router.back()} />
        <Text style={{ flex: 1, fontFamily: LETRA.titulo, fontSize: 22, color: c.texto }}>Food match</Text>
      </View>
      {!conZona ? (
        <Texto tipo="suave">Salen sitios de Madrid: pon «De dónde eres» en tus ajustes para ver también los de tu zona.</Texto>
      ) : null}
      {error ? <Info tipo="error">{error}</Info> : null}
      {cartas === null && !error ? <Cargando /> : null}
      {cartas !== null && !primera ? (
        fin ? <Info>¡Has visto todos los restaurantes que tenemos! Cada día se analizan sitios nuevos: vuelve en unos días.</Info> : <Cargando />
      ) : null}
      {primera ? (
        <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12 }}
          onLayout={(e) => setHueco({ ancho: e.nativeEvent.layout.width, alto: e.nativeEvent.layout.height })}>
          <View style={{ width: lado, height: lado + INFO_ALTO }}>
            {/* las dos con su id como clave y en el mismo sitio: la de debajo, al subir, no se vuelve a montar */}
            {(segunda ? [segunda, primera] : [primera]).map((t) => (t === primera ? (
              <Animated.View key={t.id} {...arrastre.panHandlers}
                style={[estilos.enPila, { transform: [{ translateX: pos }, { rotate: giro }] }]}>
                <Carta carta={t} arriba si={si} no={no} />
              </Animated.View>
            ) : (
              <Animated.View key={t.id} style={[estilos.enPila, { transform: [{ scale: 0.96 }, { translateY: 10 }] }]}>
                <Carta carta={t} />
              </Animated.View>
            )))}
          </View>
          <View style={{ flexDirection: 'row', justifyContent: 'center', gap: 28 }}>
            <Pressable accessibilityRole="button" accessibilityLabel="No me gusta" onPress={() => irse(false)}
              style={({ pressed }) => [estilos.botonRedondo, { backgroundColor: c.fondo2, borderColor: '#DC2626', transform: [{ scale: pressed ? 0.92 : 1 }] }]}>
              <Text style={{ fontSize: 28, fontFamily: LETRA.negrita, color: '#DC2626' }}>✕</Text>
            </Pressable>
            <Pressable accessibilityRole="button" accessibilityLabel="Me gusta: añadir a mi lista" onPress={() => irse(true)}
              style={({ pressed }) => [estilos.botonRedondo, { backgroundColor: c.fondo2, borderColor: '#16A34A', transform: [{ scale: pressed ? 0.92 : 1 }] }]}>
              <Text style={{ fontSize: 28, fontFamily: LETRA.negrita, color: '#16A34A' }}>♥</Text>
            </Pressable>
          </View>
        </View>
      ) : null}
      {anadida ? <Anadido carta={anadida} alCerrar={() => setAnadida(null)} /> : null}
    </View>
  );
}

const estilos = StyleSheet.create({
  tarjeta: {
    borderRadius: 20, overflow: 'hidden', borderWidth: 1,
    shadowColor: '#000', shadowOpacity: 0.14, shadowRadius: 12, shadowOffset: { width: 0, height: 8 }, elevation: 6,
  },
  barras: { position: 'absolute', zIndex: 1, top: 8, left: 10, right: 10, flexDirection: 'row', gap: 4 },
  barra: { flex: 1, height: 4, borderRadius: 2 },
  mapa: {
    position: 'absolute', zIndex: 1, top: 22, right: 12, width: 96, height: 96, borderRadius: 14, overflow: 'hidden',
    borderWidth: 2, borderColor: '#FFFFFF',
  },
  cerrarMapa: {
    position: 'absolute', top: 12, right: 12, width: 36, height: 36, borderRadius: 18, alignItems: 'center',
    justifyContent: 'center', backgroundColor: 'rgba(0,0,0,0.6)',
  },
  enPila: { position: 'absolute', top: 0, left: 0, right: 0 },
  info: { paddingTop: 12, paddingHorizontal: 16, paddingBottom: 14, gap: 3 },
  nombre: { fontFamily: LETRA.titulo, fontSize: 22, lineHeight: 26 },
  conFicha: { paddingRight: 96 },
  verFicha: {
    position: 'absolute', top: 12, right: 12, flexDirection: 'row', alignItems: 'center', gap: 4,
    paddingVertical: 4, paddingHorizontal: 9, borderRadius: 999, borderWidth: 1,
  },
  verFichaTexto: { fontFamily: LETRA.semi, fontSize: 12.5 },
  localidad: { fontFamily: LETRA.semi, fontSize: 14.5 },
  meta: { fontFamily: LETRA.normal, fontSize: 14 },
  motivo: {
    alignSelf: 'flex-start', marginTop: 4, paddingVertical: 3, paddingHorizontal: 10, borderRadius: 999, overflow: 'hidden',
    fontFamily: LETRA.normal, fontSize: 12.3,
  },
  sello: {
    position: 'absolute', zIndex: 3, top: 26, paddingVertical: 4, paddingHorizontal: 12, borderWidth: 3, borderRadius: 10,
    fontFamily: LETRA.negrita, fontSize: 22.5, letterSpacing: 1.35, backgroundColor: 'rgba(255, 255, 255, 0.85)', overflow: 'hidden',
  },
  selloSi: { left: 18, color: '#15803D', borderColor: '#15803D', transform: [{ rotate: '-12deg' }] },
  selloNo: { right: 18, color: '#B91C1C', borderColor: '#B91C1C', transform: [{ rotate: '12deg' }] },
  botonRedondo: {
    width: 64, height: 64, borderRadius: 32, borderWidth: 2, alignItems: 'center', justifyContent: 'center',
    shadowColor: '#000', shadowOpacity: 0.12, shadowRadius: 6, shadowOffset: { width: 0, height: 4 }, elevation: 3,
  },
  ok: {
    paddingVertical: 6, paddingHorizontal: 16, borderRadius: 999, overflow: 'hidden', fontFamily: LETRA.negrita, color: '#FFFFFF',
    backgroundColor: '#16A34A',
  },
  gusto: {
    width: '100%', paddingTop: 12, paddingHorizontal: 16, paddingBottom: 14, borderRadius: 18,
    shadowColor: '#000', shadowOpacity: 0.25, shadowRadius: 12, shadowOffset: { width: 0, height: 8 }, elevation: 8,
  },
  avatar: {
    width: 56, height: 56, borderRadius: 28, overflow: 'hidden', alignItems: 'center', justifyContent: 'center',
    borderWidth: 3, shadowColor: '#E11D48', shadowOpacity: 1, shadowRadius: 0, shadowOffset: { width: 0, height: 0 },
  },
});
