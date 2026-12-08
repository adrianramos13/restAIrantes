// Los 4 reels de Usmea con Pimentón. Cada escena entra en una marca de la voz (datos/<id>.json → marcas), así la
// imagen cae en la palabra. Restaurantes y nombres inventados.
import React from "react";
import { AbsoluteFill, Audio, staticFile } from "remotion";
import {
  BUSTO, C, Camara, Chip, Cierre, Datos, Destello, Estrella, Fondo, Pimenton, Resultado, Sello, Subtitulos, TEXTO,
  TITULO, Titular, suave, tramo, usePop, useT,
} from "./comun";
import d1 from "./datos/1_la_lista_eterna.json";
import d2 from "./datos/2_me_da_igual.json";
import d3 from "./datos/3_soy_pimenton.json";
import d4 from "./datos/4_food_match.json";

export const DATOS: Record<string, Datos> = {
  "1_la_lista_eterna": d1 as Datos, "2_me_da_igual": d2 as Datos, "3_soy_pimenton": d3 as Datos, "4_food_match": d4 as Datos,
};
const Voz: React.FC<{ id: string }> = ({ id }) => <Audio src={staticFile(`usmea/${id}/voz.wav`)} />;
const entre = (t: number, a: number, b: number) => t >= a && t < b;
const PIN = "M12 0C5.4 0 0 5.2 0 11.7 0 20.5 12 30 12 30s12-9.5 12-18.3C24 5.2 18.6 0 12 0z";

// ------------------------------------------------------------------ lista de «Guardados» que corre
const SITIOS = ["Taberna El Cucharón", "Ramen Kumo", "Brunch de los Lunes", "Tacos La Güera", "Forno di Nonna",
  "Casa Pimienta", "Sushi Nami", "La Croqueta Feliz", "Bao Bao Bar", "Arrocería El Grano", "Pollos Don Braso",
  "Café Tostado", "Dim Sum Lotus", "La Vermutería", "Burger Ñam", "Asador La Brasa", "Poke Ola", "Tasca Tomate"];
const FILA = 132;

const ListaGuardados: React.FC<{ desplazamiento: number; marcar?: number; alto?: number; top?: number; desenfoque?: number }> =
  ({ desplazamiento, marcar, alto = 900, top = 560, desenfoque = 0 }) => {
    const primera = Math.floor(desplazamiento / FILA);
    const filas = Array.from({ length: Math.ceil(alto / FILA) + 1 }, (_, i) => primera + i);
    return (
      <div style={{ position: "absolute", left: 70, width: 860, top, height: alto, background: C.blanco, borderRadius: 44,
        overflow: "hidden", boxShadow: "0 24px 60px rgba(60,30,10,0.18)" }}>
        <div style={{ filter: `blur(${desenfoque}px)` }}>
          {filas.map((i) => (
            <div key={i} style={{ position: "absolute", left: 0, right: 0, top: i * FILA - desplazamiento, height: FILA,
              display: "flex", alignItems: "center", gap: 28, padding: "0 40px", borderBottom: `2px solid ${C.gris}`,
              outline: marcar === i ? `10px solid ${C.rojo}` : "none", outlineOffset: -14, borderRadius: marcar === i ? 26 : 0 }}>
              <svg width={52} height={66} viewBox="0 0 24 30"><path d={PIN} fill="#EA4335" /><circle cx={12} cy={11.5} r={4.5} fill="white" /></svg>
              <div>
                <div style={{ fontFamily: TEXTO, fontWeight: 800, fontSize: 44, color: C.tinta }}>{SITIOS[i % SITIOS.length]}</div>
                <div style={{ fontFamily: TEXTO, fontWeight: 600, fontSize: 30, color: C.suave }}>Guardado</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  };

// ================================================================== 1 · La lista eterna
export const ReelLista: React.FC = () => {
  const d = DATOS["1_la_lista_eterna"];
  const m = d.marcas;
  const t = useT();
  // la lista corre cada vez más rápido y frena en seco en «¡A uno!»
  const hasta = Math.min(t, m.uno);
  const v = 600 * hasta + 900 * hasta * hasta;
  const contador = Math.round(240 + 107 * suave(tramo(t, 0, 1.3)));
  const entraPim = usePop(m.trae, 170, 13);
  return (
    <AbsoluteFill>
      <Voz id={d.id} />
      <Camara golpes={[m.uno, m.ir]} zooms={[[m.uno, 1.08], [m.trae, 1]]}>
        {t < m.trae && (
          <>
            <Fondo />
            <ListaGuardados desplazamiento={v} top={640} alto={780} desenfoque={t < m.uno ? Math.min(6, t * 2.5) : 0}
              marcar={t >= m.uno ? Math.floor(v / FILA) + 3 : undefined} />
            {t < m.uno && (
              <div style={{ position: "absolute", left: 70, top: 250, fontFamily: TITULO, fontWeight: 900, fontSize: 210,
                color: C.rojo, lineHeight: 0.9, letterSpacing: -6 }}>{contador}
                <div style={{ fontFamily: TEXTO, fontWeight: 900, fontSize: 56, color: C.tinta, letterSpacing: 0 }}>SITIOS GUARDADOS</div>
              </div>
            )}
            <Titular texto={"Y siempre\nel mismo."} desde={m.uno} y={300} tam={110} />
            <Sello texto="EL DE SIEMPRE" desde={m.mismo} x={600} y={1120} color={C.rojo} giro={-9} tam={80} />
          </>
        )}
        {entre(t, m.trae, m.deja) && (
          <>
            <Fondo trama="#E8DCCD" />
            <Pimenton datos={d} alto={1150} x={620 + (1 - entraPim) * 900} y={1260} giro={(1 - entraPim) * 12} />
            <Resultado nombre="Ramen Kumo" nota="4,6" desde={m.ramen} y={330}
              chips={[{ texto: "a 12 min", desde: m.min }, { texto: "15-25 €", desde: m.min + 0.35 }]}
              pedir={{ texto: "gyozas", desde: m.gyozas }} />
          </>
        )}
      </Camara>
      <Cierre datos={d} desde={m.deja} frase={"Deja de guardar sitios.\nEmpieza a ir."} />
      <Destello en={m.trae} />
      <Subtitulos datos={d} ocultar={[[m.deja, 99]]} />
    </AbsoluteFill>
  );
};

// ================================================================== 2 · «Me da igual»
const COLORES: Record<string, string> = { Laura: "#008069", Dani: "#B05200", Marta: "#7838AA", Javi: "#1E64BE" };
const Burbuja: React.FC<{ quien: string; texto: string; desde: number; y: number; atenuada?: boolean }> =
  ({ quien, texto, desde, y, atenuada = false }) => {
    const p = usePop(desde, 260, 16);
    const t = useT();
    if (t < desde) return null;
    return (
      <div style={{ position: "absolute", top: y, left: 60, maxWidth: 760, background: C.blanco, borderRadius: 30,
        padding: "18px 30px 22px", boxShadow: "0 3px 6px rgba(0,0,0,0.08)", opacity: atenuada ? 0.35 : 1,
        transform: `scale(${0.6 + 0.4 * p})`, transformOrigin: "0 0" }}>
        <div style={{ fontFamily: TEXTO, fontWeight: 800, fontSize: 38, color: COLORES[quien] }}>{quien}</div>
        <div style={{ fontFamily: TEXTO, fontWeight: 600, fontSize: 58, color: C.tinta }}>{texto}</div>
      </div>
    );
  };
const Cabecera: React.FC = () => (
  <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 250, background: "#075E54", display: "flex",
    alignItems: "flex-end", padding: "0 60px 34px", gap: 24 }}>
    <div style={{ width: 84, height: 84, borderRadius: 42, background: C.naranja }} />
    <div>
      <div style={{ fontFamily: TEXTO, fontWeight: 800, fontSize: 44, color: C.blanco }}>Cena del viernes</div>
      <div style={{ fontFamily: TEXTO, fontWeight: 600, fontSize: 30, color: "#CDE8E3" }}>Laura, Dani, Marta, Javi</div>
    </div>
  </div>
);

export const ReelGrupo: React.FC = () => {
  const d = DATOS["2_me_da_igual"];
  const m = d.marcas;
  const t = useT();
  const enfado = usePop(m.grito, 220, 10);
  return (
    <AbsoluteFill>
      <Voz id={d.id} />
      <Camara golpes={[m.grito, m.broma, m.resuelto]} zooms={[[m.m3, 1.06], [m.m43, 1], [m.broma, 1.12], [m.taberna, 1]]}>
        {t < m.m43 && (
          <>
            <Fondo color="#ECE5DD" />
            <Cabecera />
            <Burbuja quien="Laura" texto="¿Dónde cenamos el viernes?" desde={0} y={330} />
            <Burbuja quien="Dani" texto="me da igual" desde={m.m1} y={540} />
            <Burbuja quien="Marta" texto="lo que queráis" desde={m.m2} y={750} />
            <Burbuja quien="Javi" texto="yo como de todo" desde={m.m3} y={960} />
          </>
        )}
        {entre(t, m.m43, m.grito) && (
          <>
            <Fondo color={C.tinta} />
            {Array.from({ length: 14 }, (_, i) => (
              <div key={i} style={{ position: "absolute", top: 1900 - (((t - m.m43) * 2600 + i * 190) % 2660),
                left: i % 2 ? 360 : 60, width: 560, height: 120, borderRadius: 30, background: "rgba(255,255,255,0.12)",
                filter: "blur(2px)" }} />
            ))}
            <div style={{ position: "absolute", top: 560, width: "100%", textAlign: "center", fontFamily: TITULO, fontWeight: 900,
              fontSize: 300, color: C.naranja, lineHeight: 1 }}>{Math.round(43 * suave(tramo(t, m.m43, m.m43 + 0.9)))}</div>
            <div style={{ position: "absolute", top: 880, width: "100%", textAlign: "center", fontFamily: TEXTO, fontWeight: 900,
              fontSize: 64, color: C.crema }}>MENSAJES DESPUÉS…</div>
          </>
        )}
        {entre(t, m.grito, m.taberna) && (
          <>
            <Fondo color={C.rojo} trama="#B00F15" />
            <Pimenton datos={d} alto={2050} x={540} y={1430} recorte={BUSTO} escala={0.75 + 0.25 * enfado} />
            <Sello texto="¡NI DE BROMA!" desde={m.broma} x={540} y={420} color={C.tinta} giro={-7} tam={100} />
          </>
        )}
        {entre(t, m.taberna, m.resuelto) && (
          <>
            <Fondo color="#ECE5DD" />
            <Cabecera />
            <Burbuja quien="Dani" texto="me da igual" desde={0} y={290} atenuada />
            <Resultado nombre="Taberna El Cucharón" nota="4,7" desde={m.taberna} y={420}
              chips={[{ texto: "a 9 min", desde: m.croquetas }, { texto: "20-30 €", desde: m.croquetas + 0.3 }]}
              pedir={{ texto: "croquetas", desde: m.croquetas + 1.0 }} />
            <Burbuja quien="Laura" texto="perfecto" desde={m.croquetas + 1.3} y={940} />
            <Burbuja quien="Javi" texto="VAMOS" desde={m.croquetas + 1.75} y={1100} />
          </>
        )}
      </Camara>
      <Cierre datos={d} desde={m.resuelto} frase="Resuelto en 10 segundos." />
      <Destello en={m.grito} />
      <Subtitulos datos={d} ocultar={[[m.m1, m.m43], [m.resuelto, 99]]} claro={entre(t, m.m43, m.grito)} />
    </AbsoluteFill>
  );
};

// ================================================================== 3 · Soy Pimentón
const Pin: React.FC<{ desde: number; x0: number; y0: number; x1: number; y1: number }> = ({ desde, x0, y0, x1, y1 }) => {
  const t = useT();
  const p = tramo(t, desde, desde + 0.7);
  if (p <= 0 || p >= 1) return null;
  const e = suave(p);
  return (
    <svg width={70} height={88} viewBox="0 0 24 30" style={{ position: "absolute", left: x0 + (x1 - x0) * e,
      top: y0 + (y1 - y0) * e - Math.sin(Math.PI * p) * 120, opacity: 1 - p * 0.6, transform: `scale(${1 - 0.5 * p})` }}>
      <path d={PIN} fill="#EA4335" />
      <circle cx={12} cy={11.5} r={4.5} fill="white" />
    </svg>
  );
};

export const ReelPresentacion: React.FC = () => {
  const d = DATOS["3_soy_pimenton"];
  const m = d.marcas;
  const t = useT();
  const entraLista = usePop(m.lista, 170, 14);
  return (
    <AbsoluteFill>
      <Voz id={d.id} />
      <Camara golpes={[m.para]} zooms={[[m.escucha, 1.14], [m.soy, 1], [m.donde, 1.05], [m.cerca, 1]]}>
        {t < m.soy && (
          <>
            <Fondo color={C.rojo} trama="#B00F15" />
            <Pimenton datos={d} alto={2100} x={560} y={1420} recorte={BUSTO} />
            <Sello texto="¡PARA!" desde={m.para} x={520} y={380} color={C.tinta} giro={-8} tam={150} />
          </>
        )}
        {entre(t, m.soy, m.lista) && (
          <>
            <Fondo trama="#E8DCCD" />
            <Pimenton datos={d} alto={1250} x={500} y={1150} />
            <div style={{ position: "absolute", left: 70, top: 280 }}>
              <Chip texto="PIMENTÓN · OLFATEADOR JEFE" desde={m.soy + 0.1} fondo={C.tinta} color={C.crema} tam={42} />
            </div>
            {[0, 1, 2, 3, 4].map((i) => (
              <Pin key={i} desde={m.huelo + 0.15 + i * 0.22} x0={[980, 60, 900, 120, 1000][i]} y0={[400, 300, 1500, 1350, 900][i]}
                x1={730} y1={500} />
            ))}
          </>
        )}
        {entre(t, m.lista, m.cerca) && (
          <>
            <Fondo />
            <div style={{ position: "absolute", left: (1 - entraLista) * 1100, top: 0, width: 1080, height: 1920 }}>
              <ListaGuardados desplazamiento={Math.min(t, m.donde) * 900 - m.lista * 900} top={300} alto={820}
                desenfoque={t < m.donde ? 3 : 0}
                marcar={t >= m.donde ? Math.floor(((m.donde - m.lista) * 900) / FILA) + 2 : undefined} />
            </div>
            <Pimenton datos={d} alto={1300} x={330} y={1610} recorte={BUSTO} />
          </>
        )}
        {entre(t, m.cerca, m.usmea) && (
          <>
            <Fondo trama="#E8DCCD" />
            <Resultado nombre="Ramen Kumo" nota="4,6" desde={m.cerca - 0.25} y={330}
              chips={[{ texto: "a 12 min", desde: m.cerca }, { texto: "15-25 €", desde: m.precio }]}
              pedir={{ texto: "gyozas y tonkotsu", desde: m.pedir }} />
            <Pimenton datos={d} alto={1300} x={330} y={1610} recorte={BUSTO} />
          </>
        )}
      </Camara>
      <Cierre datos={d} desde={m.usmea} frase="Husmea dónde comer." />
      <Destello en={m.donde} />
      <Subtitulos datos={d} ocultar={[[m.usmea, 99]]} claro={t < m.soy} />
    </AbsoluteFill>
  );
};

// ================================================================== 4 · Food match
type CartaDatos = { nombre: string; cocina: string; nota: string; precio: string; color: string; lado: number; sale: string };
const CARTAS: CartaDatos[] = [
  { nombre: "Pizzería Masa Madre", cocina: "ITALIANA", nota: "4,4", precio: "15-25 €", color: "#E05C34", lado: -1, sale: "c1x" },
  { nombre: "Arrocería El Grano", cocina: "ARROCES", nota: "4,3", precio: "25-35 €", color: "#D6A028", lado: -1, sale: "c2x" },
  { nombre: "Ramen Kumo", cocina: "JAPONESA", nota: "4,6", precio: "15-25 €", color: "#BE2828", lado: 1, sale: "c3x" },
  { nombre: "Tacos La Güera", cocina: "MEXICANA", nota: "4,5", precio: "10-20 €", color: "#288C5A", lado: 1, sale: "c4x" },
];

const Carta: React.FC<{ c: CartaDatos; x: number; y: number; giro: number; escala: number }> = ({ c, x, y, giro, escala }) => (
  <div style={{ position: "absolute", left: x - 380, top: y, width: 760, height: 940, background: C.blanco, borderRadius: 48,
    boxShadow: "0 24px 60px rgba(60,30,10,0.22)", transform: `rotate(${giro}deg) scale(${escala})`, overflow: "hidden" }}>
    <div style={{ height: 620, background: c.color, display: "flex", alignItems: "center", justifyContent: "center",
      fontFamily: TITULO, fontWeight: 900, fontSize: 110, color: "rgba(255,255,255,0.92)" }}>{c.cocina}</div>
    <div style={{ padding: "34px 50px" }}>
      <div style={{ fontFamily: TITULO, fontWeight: 900, fontSize: 62, color: C.tinta }}>{c.nombre}</div>
      <div style={{ fontFamily: TEXTO, fontWeight: 600, fontSize: 42, color: C.tinta, marginTop: 12 }}>
        <Estrella tam={38} /> {c.nota} · {c.precio}</div>
    </div>
  </div>
);

export const ReelMatch: React.FC = () => {
  const d = DATOS["4_food_match"];
  const m = d.marcas;
  const t = useT();
  const anadidos = usePop(m.lista, 200, 13);
  const filas = [usePop(m.lista + 0.35, 260, 14), usePop(m.lista + 0.65, 260, 14)];
  const vivas = CARTAS.filter((c) => t < m[c.sale] + 0.83);
  return (
    <AbsoluteFill>
      <Voz id={d.id} />
      <Camara zooms={[[m.c3x, 1.05], [m.c4, 1]]}>
        <Fondo trama="#E8DCCD" />
        {t < m.lista && (
          <>
            {t < m.c1 && <Titular texto={"Tinder…\npero de restaurantes"} desde={0} y={190} tam={96} />}
            {[...vivas].reverse().map((c) => {
              const encima = vivas.indexOf(c);   // 0 = la de arriba
              const sale = m[c.sale] + 0.45;   // el sello se lee antes de que la carta salga
              const p = tramo(t, sale, sale + 0.38);
              const x = 540 + c.lado * suave(p) * 1300;
              return (
                <React.Fragment key={c.nombre}>
                  <Carta c={c} x={x} y={400 + encima * 22 - p * 80} giro={c.lado * 20 * p} escala={1 - encima * 0.04} />
                  {encima === 0 && (c.lado < 0
                    ? <Sello texto="PASO" desde={m[c.sale]} x={x + 160} y={640} color={C.rojo} giro={14} tam={96} />
                    : <Sello texto="ME GUSTA" desde={m[c.sale]} x={x - 120} y={640} color={C.verde} giro={-14} tam={90} />)}
                </React.Fragment>
              );
            })}
          </>
        )}
        {entre(t, m.lista, m.fm) && (
          <div style={{ position: "absolute", left: 70, right: 150, top: 420, background: C.blanco, borderRadius: 44,
            padding: "50px 56px", boxShadow: "0 24px 60px rgba(60,30,10,0.22)", transform: `scale(${anadidos})` }}>
            <div style={{ fontFamily: TEXTO, fontWeight: 800, fontSize: 36, letterSpacing: 5, color: C.verde }}>AÑADIDOS A TU LISTA</div>
            {["Ramen Kumo", "Tacos La Güera"].map((n, i) => (
              <div key={n} style={{ display: "flex", alignItems: "center", gap: 26, marginTop: 34,
                transform: `scale(${filas[i]})`, transformOrigin: "0 50%" }}>
                <div style={{ width: 70, height: 70, borderRadius: 35, background: C.verde, color: C.blanco, fontSize: 48,
                  display: "flex", alignItems: "center", justifyContent: "center", fontFamily: TEXTO, fontWeight: 900 }}>✓</div>
                <div style={{ fontFamily: TITULO, fontWeight: 900, fontSize: 64, color: C.tinta }}>{n}</div>
              </div>
            ))}
          </div>
        )}
        {t < m.fm && <Pimenton datos={d} alto={1150} x={250} y={1720} recorte={BUSTO} />}
      </Camara>
      <Cierre datos={d} desde={m.fm} frase={"Food match.\nSolo en Usmea."} />
      <Subtitulos datos={d} ocultar={[[0, m.c1], [m.fm, 99]]} y={1420} />
    </AbsoluteFill>
  );
};
