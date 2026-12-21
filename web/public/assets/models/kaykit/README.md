# Modèles KayKit (CC0)

Packs de Kay Lousberg (www.kaylousberg.com), domaine public (CC0 1.0), pris
dans les dépôts GitHub officiels `KayKit-Game-Assets` :

- `KayKit-Dungeon-Remastered-1.0` : sol, murs et décor (`*.glb`) ;
- `KayKit-Halloween-Bits-1.0` : tombes et clôtures (`*.gltf`, `*.bin`, texture) ;
- `KayKit-Character-Pack-Adventures-1.0` et `KayKit-Character-Pack-Skeletons-1.0` :
  figurines (`characters/`).

Les figurines sont allégées (3,6 Mo → 0,4 Mo chacune) avec gltf-transform :
seules les animations `Idle`, `Walking_A`, `1H_Melee_Attack_Chop`, `Hit_A`,
`Death_A` et `Death_A_Pose` sont gardées, puis `resample`, `dedup`, `prune`
et `quantize` (extension `KHR_mesh_quantization`, lue nativement par Three.js).
