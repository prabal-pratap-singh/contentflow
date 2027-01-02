/**
 * The sets Blender can build (blender/sets.py, SETTINGS). The script-writer picks one per scene;
 * the description is what it reads. Keep the names in sync with sets.py: the smoke test
 * (`npm run blender:smoke`) renders every name here, so a mismatch fails there.
 */
export const SCENE_SETTINGS = {
  meadow: 'open grassy field with flowers, trees and hills; sunny, everyday outdoors',
  forest: 'dense trees, mushrooms and a fallen log; exploring, hiding, woodland animals',
  riverbank: 'grassy bank right in front of a flowing river, reeds, rocks and a log; water animals, fishing, crossing',
  lake: 'shore of a calm lake with hills behind; peaceful, reflective moments',
  ocean: 'small sand island with a palm tree in the middle of rolling sea waves; open sea, being stranded, sailing',
  beach: 'sandy beach with palm trees, shells and waves coming in; summer, seaside',
  underwater: 'sea floor with coral, swaying seaweed, rising bubbles and light rays; anything that happens underwater',
  sky: 'standing on a big cloud high in the sky, clouds drifting past, wind streaks; flying, weather, air, height',
  desert: 'sand dunes, cacti and rocks under strong sun; heat, dry places, survival',
  snow: 'snowy ground and pine trees with falling snow; winter, cold, polar animals',
  cliff: 'rock ledge high above a misty valley with mountains far away; being alone, freedom, courage, lookout, birds of prey, dramatic moments',
  cave: 'old mine in a cave with glowing crystals, rails with a cart, lanterns and a treasure chest; mystery, underground, mining, hidden things',
  farm: 'farm with a red barn, windmill, silo, well and rows of corn, wheat and pumpkins; farm animals, growing food, country life',
  'city-street': 'town pavement with cars driving past, colourful shops and houses, street lamps; city life, traffic, errands, meeting people',
  park: 'town park with a fountain, benches, flowers, trees and a gazebo; walks, playing, meeting friends, relaxing',
  'indoor-room': 'cosy living room with a sofa, fireplace, window and plants; home life, family, talking, explaining',
  kitchen: 'bright kitchen with a stove, fridge, sink and cupboards; cooking, food, healthy eating, chores',
  bedroom: 'bedroom with a bed, window, bedside lamp, guitar and football; sleep, mornings, dreams, children at home',
  office: 'office with a desk, computer, whiteboard and bookshelf; work, business, money, planning, teaching',
  space: 'base on the moon with domes, a rover, solar panels and craters, the Earth in a starry sky; space, planets, astronomy, moon landing',
  'alien-planet': 'strange planet with glowing alien trees, purple ground and other planets in a pink sky; aliens, science fiction, exploring other worlds',
  spaceship: 'inside a spaceship: control room with computers and a big window onto stars and a planet; space travel, robots, the future, technology',
} as const;

export type SceneSetting = keyof typeof SCENE_SETTINGS;
export const SETTING_NAMES = Object.keys(SCENE_SETTINGS) as SceneSetting[];

/** Lighting for outdoor sets. Underwater, cave, space and spaceship have their own lighting; rooms use day or night. */
export const TIMES_OF_DAY = ['day', 'sunset', 'night'] as const;
export type TimeOfDay = (typeof TIMES_OF_DAY)[number];
