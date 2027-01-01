import assert from 'node:assert/strict';
import test from 'node:test';
import type { ModelAsset } from '../src/core/types.js';
import type { AssetStore } from '../src/services/assetStore.js';
import { ModelLibrary } from '../src/services/modelLibrary.js';

function model(id: string, style: ModelAsset['style'], kind: string, source: ModelAsset['source'], tags: string[]): ModelAsset {
  return {
    id, style, kind, source, tags, uri: `file://${id}.glb`, format: 'glb',
    animations: [], sha256: id, createdAt: '2026-01-01T00:00:00.000Z', timesUsed: 0,
  };
}

function libraryWith(assets: ModelAsset[]) {
  const store: AssetStore = {
    put: async () => '',
    putJson: async () => '',
    getJson: async <T>() => assets as T,
    download: async (_uri, destination) => destination,
    publicUrl: async (uri) => uri,
    uriFor: (key) => key,
  };
  return new ModelLibrary(store, { excludePlaceholders: true });
}

test('matches a prefixed human kind to the imported human model', async () => {
  const generated = model('generated', 'human', 'human/adventurer', 'procedural', ['hiker']);
  const imported = model('adventurer', 'human', 'adventurer', 'library', ['adventurer', 'hiker']);

  const found = await libraryWith([generated, imported]).find(['human'], 'human/adventurer', ['hiker']);

  assert.equal(found?.id, 'adventurer');
});

test('uses an imported animal model for an animal character in a human-style cast', async () => {
  const generated = model('generated', 'human', 'animal/fox', 'procedural', ['fox', 'playful']);
  const imported = model('fox', 'animal', 'fox', 'library', ['fox', 'canine']);

  const found = await libraryWith([generated, imported]).find(['animal', 'human'], 'animal/fox', ['fox', 'playful']);

  assert.equal(found?.id, 'fox');
});
