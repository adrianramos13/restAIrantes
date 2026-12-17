// Piezas comunes de los reels de Usmea: marca, Pimentón que habla, subtítulos estilo «Bold» (modo Accent), cámara con
// punch-in y temblor, destello, sellos y tarjetas. Los tiempos salen de datos/<id>.json (herramientas/voz_reels.py).
import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { loadFont as fraunces } from "@remotion/google-fonts/Fraunces";
import { loadFont as inter } from "@remotion/google-fonts/Inter";
import { buildChunks, Word } from "../kit/Subtitles";

export const TITULO = fraunces("normal", { weights: ["700", "900"], subsets: ["latin"] }).fontFamily;
export const TEXTO = inter("normal", { weights: ["600", "800", "900"], subsets: ["latin"] }).fontFamily;
export const C = { rojo: "#D0141A", naranja: "#F7941D", crema: "#FBF7F2", tinta: "#1F1A14", gris: "#E8E2DA",
  suave: "#786E64", verde: "#22A05A", blanco: "#FFFFFF" };

export type Palabra = Word & { enfasis?: boolean };
export type Datos = { id: string; fps: number; duracion: number; fin_voz: number; palabras: Palabra[];
  marcas: Record<string, number>; boca: number[] };

// ------------------------------------------------------------------ tiempo
export const useT = () => useCurrentFrame() / useVideoConfig().fps;
export const tramo = (t: number, a: number, b: number) =>
  interpolate(t, [a, b], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
export const suave = (x: number) => Easing.out(Easing.cubic)(x);
/** Muelle con rebote suave (tono «bold»: se permite pasarse un poco) que arranca en el segundo `desde`. */
export const usePop = (desde: number, rigidez = 180, amort = 12) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: f - Math.round(desde * fps), fps, config: { stiffness: rigidez, damping: amort } });
};

// ------------------------------------------------------------------ Pimentón
const BASE = { w: 921, h: 1443, bisagra: [395, 548], punta: [762, 534] };
const GRADOS_MAX = 5.5;   // con más, el hueco ocupa todo el hocico y la boca parece enorme
export const BUSTO: [number, number, number, number] = [110, 0, 921, 720];

/** Pimentón con la mandíbula girando según la voz. `alto` = px del dibujo entero; `recorte` = [x0, y0, x1, y1] del
 *  dibujo original (BUSTO para medio cuerpo); (x, y) = centro del recorte en el lienzo. */
export const Pimenton: React.FC<{ datos: Datos; alto: number; x: number; y: number; espejo?: boolean;
  recorte?: [number, number, number, number]; giro?: number; escala?: number; opacidad?: number; habla?: boolean }> =
  ({ datos, alto, x, y, espejo = false, recorte = [0, 0, BASE.w, BASE.h], giro = 0, escala = 1, opacidad = 1, habla = true }) => {
    const f = useCurrentFrame();
    // curva 1,6: las sílabas suaves apenas abren, solo las fuertes llegan al máximo
    const abre = habla ? (datos.boca[Math.min(f, datos.boca.length - 1)] ?? 0) ** 1.6 : 0;
    const k = alto / BASE.h;
    const [x0, y0, x1, y1] = recorte;
    const a = (abre * GRADOS_MAX * Math.PI) / 180;
    const [bx, by] = BASE.bisagra;
    const [px, py] = BASE.punta;
    const dx = px - bx, dy = py - by;
    const p2 = [bx + dx * Math.cos(a) - dy * Math.sin(a), by + dx * Math.sin(a) + dy * Math.cos(a)];
    const lx = bx + dx * 0.3, ly = by + dy * 0.3 + (p2[1] - py) * 0.18;   // la lengua, cerca de la bisagra
    const cabeceo = Math.sin(f / 5) * 1.2 * abre;   // la cabeza acompaña al hablar
    return (
      <div style={{ position: "absolute", left: x - ((x1 - x0) * k) / 2, top: y - ((y1 - y0) * k) / 2,
        width: (x1 - x0) * k, height: (y1 - y0) * k, overflow: "hidden", opacity: opacidad,
        transform: `scale(${escala}) rotate(${giro + cabeceo}deg) scaleX(${espejo ? -1 : 1})`, transformOrigin: "50% 100%" }}>
        <div style={{ position: "absolute", left: -x0 * k, top: -y0 * k, width: BASE.w, height: BASE.h,
          transform: `scale(${k})`, transformOrigin: "0 0" }}>
          <Img src={staticFile("usmea/pimenton_cuerpo.png")} style={{ position: "absolute", width: BASE.w, height: BASE.h }} />
          {abre > 0.02 && (
            <svg width={BASE.w} height={BASE.h} style={{ position: "absolute", left: 0, top: 0 }}>
              <polygon points={`${bx},${by} ${px},${py} ${p2[0]},${p2[1]}`} fill="#460608" />
              <ellipse cx={lx} cy={ly} rx={30} ry={2 + 5 * abre} fill="#E2585E" transform={`rotate(${1 + abre * 2} ${lx} ${ly})`} />
              <line x1={bx} y1={by} x2={px} y2={py} stroke="#140E0A" strokeWidth={6} strokeLinecap="round" />
            </svg>
          )}
          <Img src={staticFile("usmea/pimenton_mandibula.png")} style={{ position: "absolute", width: BASE.w, height: BASE.h,
            transform: `rotate(${abre * GRADOS_MAX}deg)`, transformOrigin: `${bx}px ${by}px` }} />
        </div>
      </div>
    );
  };

// ------------------------------------------------------------------ subtítulos «Bold» (Accent)
const SUB_Y = 1330;   // centro del bloque: por encima de la interfaz de Instagram/TikTok (y > 1500)

/** 2-3 palabras en mayúsculas gruesas; la que se dice va sobre una barra naranja que se rellena de izquierda a
 *  derecha en 7 fotogramas; las de énfasis, barra roja, más grandes y con un salto. */
export const Subtitulos: React.FC<{ datos: Datos; ocultar?: [number, number][]; y?: number; claro?: boolean }> =
  ({ datos, ocultar = [], y = SUB_Y, claro = false }) => {
    const t = useT();
    const { fps } = useVideoConfig();
    const trozos = React.useMemo(() => buildChunks(datos.palabras, 3, 18), [datos]);
    if (ocultar.some(([a, b]) => t >= a && t < b)) return null;
    const trozo = trozos.find((c) => t >= c.start && t < c.end);
    if (!trozo) return null;
    const entra = suave(tramo(t, trozo.start, trozo.start + 0.12));
    return (
      <div style={{ position: "absolute", left: 60, right: 140, top: y - 80, height: 160, display: "flex",
        alignItems: "center", justifyContent: "center", flexWrap: "wrap", columnGap: 10, rowGap: 0,
        transform: `translateY(${(1 - entra) * 24}px) scale(${0.9 + 0.1 * entra})`, opacity: entra }}>
        {trozo.words.map((w, i) => {
          const p = w as Palabra;
          const dicha = t >= p.start;
          const relleno = suave(tramo(t, p.start, p.start + 7 / fps));
          const salto = p.enfasis && dicha ? 1.06 + 0.16 * Math.sin(Math.PI * Math.min(1, (t - p.start) / 0.25)) : 1;
          // cada palabra sobre su placa (crema, o tinta sobre fondos oscuros) para leerse encima de cualquier dibujo;
          // la barra de color se rellena encima al decirla
          return (
            <span key={i} style={{ position: "relative", display: "inline-block", fontFamily: TEXTO, fontWeight: 900,
              fontSize: p.enfasis ? 84 : 70, lineHeight: 1.08, letterSpacing: -1, textTransform: "uppercase",
              padding: "2px 14px 6px", color: dicha ? (p.enfasis ? C.crema : C.tinta) : claro ? C.crema : C.tinta,
              transform: `scale(${salto})`, marginBottom: 8 }}>
              <span style={{ position: "absolute", left: 0, right: 0, top: 4, bottom: 2, borderRadius: 12,
                background: claro ? C.tinta : C.crema, boxShadow: "0 6px 16px rgba(31,26,20,0.18)" }} />
              <span style={{ position: "absolute", left: 0, top: 4, bottom: 2, borderRadius: 12,
                background: p.enfasis ? C.rojo : C.naranja, width: `${relleno * 100}%` }} />
              <span style={{ position: "relative" }}>{p.text.replace(/[«»"]/g, "")}</span>
            </span>
          );
        })}
      </div>
    );
  };

// ------------------------------------------------------------------ cámara: punch-in y temblor
/** Envuelve la escena. `golpes`: segundos con temblor (0,28 s que se apaga); `zooms`: [segundo, escala] escalonados. */
export const Camara: React.FC<{ children: React.ReactNode; golpes?: number[]; zooms?: [number, number][] }> =
  ({ children, golpes = [], zooms = [] }) => {
    const t = useT();
    let dx = 0, dy = 0;
    golpes.forEach((g, i) => {
      const p = (t - g) / 0.28;
      if (p >= 0 && p < 1) {
        dx += Math.sin((t - g) * 95 + i) * 18 * (1 - p);
        dy += Math.cos((t - g) * 120 + i * 2) * 12 * (1 - p);
      }
    });
    let z = 1;
    zooms.forEach(([g, e]) => {
      if (t >= g) z = z + (e - z) * suave(tramo(t, g, g + 0.18));
    });
    return <AbsoluteFill style={{ transform: `translate(${dx}px, ${dy}px) scale(${z})` }}>{children}</AbsoluteFill>;
  };

/** Destello blanco de 5 fotogramas (tono «bold»: como mucho 3 por vídeo). */
export const Destello: React.FC<{ en: number }> = ({ en }) => {
  const t = useT();
  const o = t >= en ? interpolate(t - en, [0, 0.17], [0.85, 0], { extrapolateRight: "clamp" }) : 0;
  return o > 0 ? <AbsoluteFill style={{ background: "white", opacity: o }} /> : null;
};

// ------------------------------------------------------------------ piezas
export const Fondo: React.FC<{ color?: string; trama?: string }> = ({ color = C.crema, trama }) => (
  <AbsoluteFill style={{ background: color }}>
    {trama && <AbsoluteFill style={{ backgroundImage: `radial-gradient(${trama} 3px, transparent 3.5px)`,
      backgroundSize: "44px 44px", opacity: 0.5 }} />}
  </AbsoluteFill>
);

/** Titular grande arriba (zona libre: de y 250 hacia abajo, fuera de la columna derecha de botones). */
export const Titular: React.FC<{ texto: string; desde: number; y?: number; color?: string; tam?: number }> =
  ({ texto, desde, y = 280, color = C.tinta, tam = 104 }) => {
    const p = usePop(desde);
    const t = useT();
    if (t < desde) return null;
    return (
      <div style={{ position: "absolute", left: 70, right: 150, top: y, fontFamily: TITULO, fontWeight: 900,
        fontSize: tam, lineHeight: 1.0, color, letterSpacing: -2, transform: `scale(${0.7 + 0.3 * p})`,
        transformOrigin: "0% 50%", opacity: Math.min(1, p * 1.5), whiteSpace: "pre-line" }}>{texto}</div>
    );
  };

export const Sello: React.FC<{ texto: string; desde: number; x: number; y: number; color: string; giro?: number;
  tam?: number }> = ({ texto, desde, x, y, color, giro = -10, tam = 92 }) => {
  const p = usePop(desde, 260, 14);
  const t = useT();
  if (t < desde) return null;
  return (
    <div style={{ position: "absolute", left: x, top: y, transform: `translate(-50%, -50%) rotate(${giro}deg) scale(${2.2 - 1.2 * p})`,
      opacity: Math.min(1, p * 2), border: `12px solid ${color}`, borderRadius: 26, padding: "6px 30px", color,
      fontFamily: TITULO, fontWeight: 900, fontSize: tam, letterSpacing: 2, background: "rgba(251,247,242,0.9)",
      whiteSpace: "nowrap" }}>{texto}</div>
  );
};

export const Estrella: React.FC<{ tam?: number; color?: string }> = ({ tam = 34, color = C.naranja }) => (
  <svg width={tam} height={tam} viewBox="0 0 24 24" style={{ verticalAlign: "-4px" }}>
    <path d="M12 2l2.9 6.6 7.1.6-5.4 4.7 1.6 7-6.2-3.7-6.2 3.7 1.6-7L2 9.2l7.1-.6z" fill={color} />
  </svg>
);

export const Chip: React.FC<{ texto: React.ReactNode; desde: number; fondo?: string; color?: string; tam?: number }> =
  ({ texto, desde, fondo = C.gris, color = C.tinta, tam = 40 }) => {
    const p = usePop(desde, 300, 14);
    const t = useT();
    if (t < desde) return null;
    return (
      <span style={{ display: "inline-block", background: fondo, color, borderRadius: 999, padding: "10px 26px",
        fontFamily: TEXTO, fontWeight: 800, fontSize: tam, transform: `scale(${p})` }}>{texto}</span>
    );
  };

/** Tarjeta «Hoy toca»: nombre, nota y chips que aparecen en sus palabras. */
export const Resultado: React.FC<{ nombre: string; nota: string; chips: { texto: string; desde: number }[];
  pedir?: { texto: string; desde: number }; desde: number; y?: number; ancho?: number }> =
  ({ nombre, nota, chips, pedir, desde, y = 700, ancho = 860 }) => {
    const p = usePop(desde, 200, 13);
    const t = useT();
    if (t < desde) return null;
    return (
      <div style={{ position: "absolute", left: 60, top: y, width: ancho, background: C.blanco, borderRadius: 44,
        padding: "40px 50px", boxShadow: "0 24px 60px rgba(60,30,10,0.22)",
        transform: `translateY(${(1 - p) * 300}px) rotate(${(1 - p) * -6}deg)`, opacity: Math.min(1, p * 2) }}>
        <div style={{ fontFamily: TEXTO, fontWeight: 800, fontSize: 32, letterSpacing: 6, color: C.rojo }}>HOY TOCA</div>
        <div style={{ fontFamily: TITULO, fontWeight: 900, fontSize: 80, color: C.tinta, lineHeight: 1.05, marginTop: 8 }}>{nombre}</div>
        <div style={{ display: "flex", gap: 14, flexWrap: "wrap", marginTop: 24 }}>
          <Chip texto={<><Estrella /> {nota}</>} desde={desde + 0.2} />
          {chips.map((c, i) => <Chip key={i} texto={c.texto} desde={c.desde} />)}
        </div>
        {pedir && t >= pedir.desde && (
          <div style={{ fontFamily: TEXTO, fontWeight: 600, fontSize: 40, color: C.suave, marginTop: 22,
            opacity: tramo(t, pedir.desde, pedir.desde + 0.15) }}>
            Pide: <span style={{ color: C.tinta, fontWeight: 800, background: `linear-gradient(transparent 55%, ${C.naranja}88 55%)` }}>{pedir.texto}</span>
          </div>
        )}
      </div>
    );
  };

/** Cierre común: icono, «Usmea», frase y «Muy pronto en la App Store», con Pimentón hablando abajo a la izquierda. */
export const Cierre: React.FC<{ datos: Datos; desde: number; frase: string }> = ({ datos, desde, frase }) => {
  const t = useT();
  const icono = usePop(desde, 200, 12);
  const nombre = usePop(desde + 0.15, 200, 14);
  const pie = usePop(desde + 0.5, 220, 14);
  const pim = usePop(desde + 0.1, 160, 12);
  if (t < desde) return null;
  return (
    <AbsoluteFill style={{ background: C.crema }}>
      <div style={{ position: "absolute", left: 400, top: 300, width: 280, height: 280, transform: `scale(${icono})` }}>
        <Img src={staticFile("usmea/icono.png")} style={{ width: 280, height: 280, borderRadius: 62 }} />
      </div>
      <div style={{ position: "absolute", top: 600, width: "100%", textAlign: "center", fontFamily: TITULO, fontWeight: 900,
        fontSize: 170, color: C.rojo, letterSpacing: -4, transform: `scale(${0.6 + 0.4 * nombre})`, opacity: Math.min(1, nombre * 2) }}>Usmea</div>
      <div style={{ position: "absolute", top: 830, left: 90, right: 90, textAlign: "center", fontFamily: TITULO, fontWeight: 700,
        fontSize: 72, color: C.tinta, lineHeight: 1.1, opacity: tramo(t, desde + 0.3, desde + 0.5), whiteSpace: "pre-line" }}>{frase}</div>
      <div style={{ position: "absolute", top: 1060, left: 540, transform: `translateX(-50%) scale(${pie})`, background: C.naranja,
        color: C.blanco, borderRadius: 999, padding: "22px 54px", fontFamily: TEXTO, fontWeight: 800, fontSize: 44, whiteSpace: "nowrap" }}>
        Muy pronto en la App Store</div>
      <Pimenton datos={datos} alto={560} x={230 - (1 - pim) * 400} y={1480} espejo />
    </AbsoluteFill>
  );
};
