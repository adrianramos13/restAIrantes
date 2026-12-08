import { Composition } from "remotion";
import { KIT_FPS, ReelCover, ReelKit, reelCoverDefaults, reelKitDefaults, reelKitMetadata } from "./ReelKit";
import { GEN } from "./gen/registry";
import { DATOS, ReelGrupo, ReelLista, ReelMatch, ReelPresentacion } from "./usmea/reels";

// Created by kit.py new. The kit (src/ReelKit.tsx, src/kit/) is updated by kit.py update; this file is yours.
export const RemotionRoot: React.FC = () => {
  return (
    <>
      {/* The template for any brand: the data comes as props (visual_plan.py export --props):
          npx remotion render ReelKit out/<name>.mp4 --props=edit/<id>/reelkit-props.json */}
      <Composition
        id="ReelKit"
        component={ReelKit}
        durationInFrames={90}
        fps={KIT_FPS}
        width={1080}
        height={1920}
        defaultProps={reelKitDefaults}
        calculateMetadata={reelKitMetadata}
      />
      {/* The cover (a still): a video frame + the hook, same props as ReelKit:
          npx remotion still ReelCover edit/<id>/cover.png --props=edit/<id>/reelkit-props.json */}
      <Composition id="ReelCover" component={ReelCover} durationInFrames={1} fps={KIT_FPS} width={1080} height={1920}
        defaultProps={reelCoverDefaults} />
      {/* Reels de Usmea (src/usmea): la duración sale de la voz (herramientas/voz_reels.py) */}
      {([["UsmeaLista", ReelLista, "1_la_lista_eterna"], ["UsmeaGrupo", ReelGrupo, "2_me_da_igual"],
        ["UsmeaPresentacion", ReelPresentacion, "3_soy_pimenton"], ["UsmeaMatch", ReelMatch, "4_food_match"]] as const).map(
        ([id, comp, datos]) => (
          <Composition key={id} id={id} component={comp} fps={30} width={1080} height={1920}
            durationInFrames={Math.round(DATOS[datos].duracion * 30)} />
        ))}
      {/* Code scenes for B-roll (codescene.py scaffold / render) */}
      {GEN.map((g) => (
        <Composition key={g.id} id={g.id} component={g.component} durationInFrames={g.durationInFrames} fps={30} width={1080} height={1920} />
      ))}
    </>
  );
};
