# Gallery provenance

The four animations are slowed frame selections from the EVERT random20 event exports. Each export depicts one replay, with the right camera on the left and the wrist camera on the right. The first displayed observation is the simulated pre-intervention frame. All subsequent observations come from the disturbed suffix. The archived exports supply no separate nominal camera stream. Per-view onset frames below come from the generator's independent nominal comparison.

| Export | Sequence in the December 5 manifests | Split | Affected object or hinge | Displayed frames | Right / wrist onset frame |
| --- | --- | --- | --- | --- | --- |
| `D1_01_FreezeCookedFood_ep7` | `FreezeCookedFood_e3ac0f937a802c4e` | Train | `cooked_food` | 96, 97, 101, 108 | 97 / 97 |
| `D2_02_PackIdenticalLunches_ep5` | `PackIdenticalLunches_da28bbfc381e5511` | Train | `tupperware1` | 243, 244, 248, 255 | 244 / 244 |
| `D3_01_SortingCleanup_ep13` | `SortingCleanup_783b22fea1d36fe7` | Val | `distr_counter` | 217, 218, 222, 229 | 218 / 218 |
| `D4_04_DryDrinkware_ep13` | `DryDrinkware_232d061088fc7401` | Train | `cab_2_right_group_rightdoorhinge` | 185, 186, 190, 197 | 186 / unconfirmed |

**Extraction.** The visual audit decoded the 20 Hz event MP4s into labeled JPEG contact sheets. Each GIF uses the four cells corresponding to frames E, E+1, E+5 and E+12 from its event sheet. Within each 512 × 320 export frame, the two 256 × 256 camera views occupy rows 26–281 inclusive. These rows retain the export's orange border at E and E+1. The GIF adds camera and frame labels, uses an indexed palette and holds frames for 1.45, 1.15, 0.65 and 1.05 seconds. No intermediate frames are synthesized.

**Identity.** Each sequence was matched against its split manifest by episode ID, source parent, recipe, HDF5 artifact SHA256 and physical-readback SHA256. The visual audit also matched the export selection, video index and per-video receipt. All four records appear in the [archived visual findings](../../docs/evert-v2/evidence/2026-12-05/sample_findings.sanitized.csv). The [evidence package](../../docs/evert-v2/evidence/2026-12-05/) identifies the manifest files.

<details><summary>SHA256 references for retained exports and gallery files</summary>

**D1_01_FreezeCookedFood_ep7**

```text
trajectory HDF5   c5741784192a4dfa13711250a7bfd91ea38349269218a204d8e270f24469fd27
physical readback 9a52a2e9bf505bce1d92d1942196ec8c99ee4a801e563aab103cdad77e902850
export receipt    fd6f06d7e1239b719aa697ca98e0d9e4a4eef5600ce2050e135c12b9f407be3f
event MP4         55a2dacd169e09f484140f12d6c81b325eb3ec0d43a03f515f66fcbc06fa27b3
event JPEG sheet  9acc32b7a8d820f7227fd6b4855b505be6ef2923f087313d6047dc7c1d65aac3
gallery GIF       75c17211109e8cc7dc42811c859695d6acddef3e741911ce71a40ccb4a3068b1
```

**D2_02_PackIdenticalLunches_ep5**

```text
trajectory HDF5   9b94f90015eb3acd6378aec2e9eb1c0ddecf3e0d8bdb07ed0c9479d2f4bae731
physical readback 3a5f1061f2ddc04dd2243859912363af40bb8488d23543b60cd1d519c490076d
export receipt    e2df724d5538ecbad0d87da9cd267a1736211f43d6161866dec057aa45cb9b94
event MP4         fa8e48dbf1b7c805da086ec7a9aad85163b835332e1237d1cfa9a65df4a0d9d7
event JPEG sheet  4879dce2795b710bbde656e24a4273ea2847319f62d377b51103f6bc9652de4f
gallery GIF       4108fd8a389c4d0f4f8c32dbb108e63fc6974e26a12d8bf87bcf870252aa99ab
```

**D3_01_SortingCleanup_ep13**

```text
trajectory HDF5   623cc379ec3978079daacf91bc22b9638bde46e5a3db7f12abbc1f5c349977c9
physical readback df8b7e138ca51451e3a49e9a0fa38b9e83f599f362edf40197a5aad04fab5164
export receipt    790af1e8aa821866f64bb365ebb04542444766b43d0ff3e7bbe4ad06852f4a11
event MP4         0c352e2dc5d77a9fe545820f5dd056b80adc865de1270c9d00dfb6903bb30329
event JPEG sheet  bc48c6831eb8fd7e7946daac7b39bb6dd1b64e35bc4bbd07e27cc13327652636
gallery GIF       8d511d18556a7b53cae74633680b6be57fd7a4d6199794765f43bbad0191e54c
```

**D4_04_DryDrinkware_ep13**

```text
trajectory HDF5   81fcf3f37f50fe183ed5308fe8995d7fda1d45ffa898209bf82bbc434595de8b
physical readback da6b01717fc9f47e2417ec767eb64e400331935ee7de6352ef457b9eb6db9d8e
export receipt    92b84f9d9e1ac504c1a76cfbfb8e18118ae23d02647a177cbf06b5bee28069f6
event MP4         f1208d7650c8d08e27c52115d2952556d45166597e284c00f77d899e96e88a10
event JPEG sheet  89899994c3f8711e1526bf1ac53f88197a9763f8a394241e3b54f01797ef84fb
gallery GIF       ab3e69526cfb792b3682d21584f91ecfebf99b5f1a429d8730becb6f51e8de59
```

</details>
