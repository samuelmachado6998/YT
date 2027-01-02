# How to direct a scene

Each scene is one JSON object. The engine builds real 3D animation from it: rigged people, organs, planets, objects, lights, camera.

World: metres. The floor is z=0. People are about 1.7 m tall (head at z=1.55, chest at z=1.2) and face the camera, which looks along +y. +x is screen right. Backgrounds start at y=2.5, so keep things between y=-1 and y=2.

Times (`t`, `until`): seconds, "40%", or an anchor on a spoken word: "@stops", "@stops+0.2", "@the#2" (second "the"). Prefer anchors: action must land on the word.

Fields
- description: one sentence.
- set: {"type", "color"}. studio = coloured sweep with a faint grid (best for people, organs and objects). dark = same, dark. room, hospital, meadow, desert (add "pyramids": true), snow, temple, ocean, space, vessel (inside an artery; "speed": [[seconds, speed], ...]; camera target [0,6,0], dist 8, lens 26).
- actors: [{"id", "character", "loc", "facing" (degrees, 0 = to camera), "top": ["tshirt"|"longsleeve"|"tank", "#hex"], "bottom": ["jeans"|"skirt", "#hex"] (for ancient or medieval people use tshirt or longsleeve plus skirt in the same wool or linen colour: it reads as a tunic; never jeans),
  "poses": [{"t", "pose", "dur"}], "expressions": [{"t", "name", "dur"}], "looks": [{"t", "yaw", "pitch"}], "walks": [{"t", "until", "to": [x,y,0], "run": true}],
  "jolts": [{"t", "power"}], "shakes": [{"t", "until", "power"}], "pallor": [{"t", "to": 0..1}],
  "xray": [{"region": "chest"|"head", "t", "until", "organs": [{"type": "heart", "scale": 1.25, "anim": [...]}]}],
  "ghost": {"flow": [{"t", "to": 0..2}], "organs": [...]}  (whole body turns to glass with glowing vessels),
  "holds": [{"type", "hand": "R"|"L", "scale": 0.2, "rot"}], "wears": [{"type": "roman_helmet", "scale": 0.24} | {"type": "stethoscope"}]}]
  "flies": [{"t", "until", "to": [x,y,z]}]: thrown or lifted through the air without stepping; give the pose "falling" or "float" at the same moment.
  A person who falls: sway, buckle (0.4 s), falling (0.4 s), lying.
  An x-ray window on a lying person only reads from above: "el" 70 to 80, close it ("until") at the moment the camera cuts away, and never move the camera to a low angle while it is open.
  "fern_marks": {"t", "until"}: red Lichtenberg branches on the skin of the left forearm (lightning only); pose check_pulse, camera on "hands", dist 0.6 to 0.95, el 35.
- props: [{"id", "type", "loc", "rot" (degrees), "scale", "color", "anim": [{"do", "t", "dur", "to", ...}]}]
  Sizes at scale 1: organs about 1.5 m, planets 1 m across, syringe 1.2 m, dna 2 m, virus 1 m, clock 1 m, tree 2 m, column 2 m, pyramid 2 m wide, sword 1 m, rocket 1.5 m, lightning 4 m tall with its foot at loc, red_cell 1 m, bubble 1 m (clear; use several at 0.03 to 0.15 for vapour, gas or boiling). water, oxygen and co2 are molecule models, not liquid or gas. Put floating subjects at z=1.2 with scale 0.5 to 0.7.
  anim: move/rotate {"to": [x,y,z]}, spin {"speed": deg/s}, scale {"to": factor}, squash {"to": 1.12} (planets: bulge at the equator; 1 = round; the prop field "squash" sets the start), appear, vanish, drop {"height"}, shake, pulse {"bpm"}, heart: beat {"bpm"}, stop, flutter; lungs: breathe {"rate"}, stop; glow {"to": 0..1}, fade_color {"to": 0..1, "color"}; thermometer: level {"to": 0..1}.
  text3d {"text"} is for one number or a very short word. ecg {"loc", "width", "height"} follows the heart prop of the same scene.
  custom builds anything else from primitives: "parts": [{"shape", "size": [x,y,z], "loc", "rot", "color", "metal", "rough", "glow", "alpha"}]. Use 5 to 30 parts and make the object recognisable. It is for simple supporting objects only: never for an animal, a person or the main subject, and at most a quarter of the scenes may rely on it alone. Add "grounded": true to props that stand on the floor.
- camera: list of shots. {"t", "target": "actor.head|chest|hips|hands|feet" | prop id | [x,y,z], "dist", "az", "el" (degrees), "orbit" (degrees travelled), "push" (0.1 = drift 10% closer), "offset", "lens", "cut": false to glide from the previous shot, "dur", "shakes": [{"t","power"}]}
  Distances with the default lens: head 0.9, head and shoulders 1.5, waist up 2.0, whole person 3.7, organ at scale 0.6: 2.2.
- sfx: [{"t", "name", "until", "gain"}], fx: [{"t", "type", "until", "to"}], transition to the next scene.

Rules
0. The subject fills most of the frame: never a mostly empty picture. When the narration names a body part that the library lacks, show the person with an x-ray window or ghost body there, not loose bubbles.
1. Something meaningful moves in every scene: a pose change, an organ working, an object arriving. Never a still picture.
2. The first frame of scene 1 already shows the most striking image. No fade-in.
3. Change set, colour, scale and angle from scene to scene; alternate people, close-ups and big views. Do not use studio more than half of the time.
4. The same person keeps the same character, top and bottom in all scenes.
5. Two camera entries in most scenes; keep the main subject in the upper two thirds, because captions sit at 73% of the height. If a face or the key object must be there, add "captions": "top" to the scene and leave the top third empty.
6. Two to four sound effects per scene, on the action.
7. Anatomy and history must be right: the heart sits slightly to the person's left, period clothing and tools only, injections go into a vein and never into an organ.
8. The last scene should end on framing close to the start of scene 1.
9. Do not open the head or show the brain by habit. Use the head x-ray only when the narration of that scene is about what happens in the brain and the picture explains it better than the person's face, body or surroundings would; then at most in two scenes, and not as the opening image unless the brain is the topic. Many videos need none.
10. A number or word next to a standing person goes above the head, never beside it or in front of the face: text3d loc [0, 0, 1.85] (2.05 for a tall man), scale 0.3 up to three characters, 0.16 up to ten; camera target [0, 0, 1.3], dist 3.3, or [0, 0, 1.42] with dist 2.7, in every shot of that scene. Do not pan to the chest or head while the text shows. Never use "spin" on a clock: it turns the whole object.
11. Lightning that strikes a person: loc at the top of the head ([0, 0, 1.55]), scale 0.6, camera target [0, 0, 1.75], dist 3.6.
12. Clothes contrast with the background: light or bright clothes on dark sets. At most three dark scenes in a video unless it is about space or night.
13. A video about a planet or physics still needs people: put the person on top of a big globe (earth at [0, 0, -1.47], scale 3, rot [20, 0, -20]; the person stands at [0, 0, 0]; camera target [0, 0, 0.4], dist 6), or show the effect on a person, a street or a landscape. At most three scenes may be only a globe with arrows.
