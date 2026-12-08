# How EVERT v2 generates disturbance trajectories

EVERT v2 tests whether a model can detect the first visible effect of an external change during manipulation using the robot's recent observations and actions. Each trajectory starts from an official RoboCasa Composite Pretrain human demonstration. A simulator branch changes a task-relevant object or door, then continues executing the demonstration's recorded actions. A second, unperturbed simulation supplies the visual comparison near the event. This creates a controlled test of whether a detector can distinguish external changes from ordinary movement of the robot and camera. [Generation and label writer](../../evert/evert_disturbance_v2/worker.py)

## Choose the intervention by its role in the task

A candidate binds a split, task, official parent episode, annotated subtask, event index, target and mutation. The generator checks the official task registry, source file hashes, episode length and camera timestamps. Candidate discovery searches native states and may reuse historical recipe parameters as seeds. The four family modules propose changes. The shared worker applies each proposed object displacement or hinge change and checks continuity and geometry, including for historical seeds. [Source and candidate discovery](../../evert/evert_disturbance_v2/discovery.py) · [Source identity and recipe keys](../../evert/evert_disturbance_v2/common.py)

| Family | What changes | How a newly discovered candidate is grounded |
| --- | --- | --- |
| [D1](../../evert/evert_disturbance_v2/interventions/d1_grasp_target.py) | The object the robot is about to pick moves. | Scan the annotated Pick for the first native observation with finger–object contact. Select a preceding event and displace that object. Bind the precontact evidence to its target, episode, source-state hash and event. |
| [D2](../../evert/evert_disturbance_v2/interventions/d2_receiver.py) | The receiving object moves during placement. | Identify movable receptacles near the gripper's recorded release destination, exclude the inferred carried object and reject ambiguous receivers. Move the receiver before release. The destination estimate uses a late-subtask fallback if no release action is found. |
| [D3](../../evert/evert_disturbance_v2/interventions/d3_obstacle.py) | A separate object moves into the upcoming workspace. | Require an inferred carried object and a distinct distractor. Use the recorded future gripper location to propose nearby positions. Compute height from the distractor's collision geometry and test support on the physical surface, including adjoining coplanar boxes. |
| [D4](../../evert/evert_disturbance_v2/interventions/d4_door.py) | An open cabinet or appliance door moves toward closure, obstructing access. | Bind an annotated access task to its fixture and an actual door hinge. Test the direct change over the swept path. In future official states, establish that the changed angle would newly intersect the robot or the identified carried object's path. The discovery path searches Place spans. The replay worker also accepts eligible pre-existing D4 recipes in Pick spans. |

D4 distinguishes the intervention instant from its consequences. The archived direct-angle method samples 65 hinge poses and requires a conservative 25 mm protected clearance during the sweep. A later robot–door collision can be the intended effect. Independent readback examines contact pairs, depth and motion along the recorded suffix under a separate post-intervention policy. A displaced object, a failed placement or a partially visible door warrants inspection in context. A video alone cannot measure mesh penetration, and a counterfactual intersection on the nominal path cannot establish which contact occurred in the disturbed rollout. [Sweep and mutation](../../evert/evert_disturbance_v2/worker.py) · [Access interference](../../evert/evert_disturbance_v2/geometry.py) · [Physical readback](../../evert/evert_disturbance_v2/physical_readback.py)

## Discover a new intervention

Use the generator's discovery commands in a writable copy of a configured release with its matching replay helpers and official source data. Set `RUN_ROOT` to that copy, `TASK` to a task in its ownership file and `EPISODE` to an official episode index.

```bash
python evert/evert_disturbance_pipeline_v2.py --root "$RUN_ROOT" inventory
python evert/evert_disturbance_pipeline_v2.py --root "$RUN_ROOT" discover --task "$TASK" --episode "$EPISODE"
```

The inventory records episodes with the required source files and annotations. Discovery writes the proposed job or its rejection evidence to `proposals/<task>/ep<episode>_round<round>/PROPOSAL.json` inside the run root. The job still needs replay, physical readback and manifest admission. [Discovery entrypoint](../../evert/evert_disturbance_pipeline_v2.py)

## Replay the same actions on two branches

The branch starts before the event so controller initialization can be checked before it influences the intervention. For event transition `E`, the worker restores the official episode XML, metadata and saved simulator state at `B = E − warmup_transitions`. It refreshes the controllers, rebases base-relative OSC goals from the restored end-effector pose, initializes the gripper and verifies that this initialization preserves the physical state. During warm-up it replays the recorded actions at native control cadence and compares body poses, end-effector pose, robot joints and velocities with the official trajectory in physical units. Comparing a world-frame position directly with a base-frame goal can introduce an artificial jump on the first action. [Branch initialization](../../evert/rpcl_branch_controller_frame_fix.py) · [Fidelity criteria](../../evert/evert_disturbance_v2/quality.py)

The intervention occurs **after recording frame E and before executing action E**. The separately warmed nominal branch must agree with the primary branch in state and rendered image immediately before injection. Both then execute the same recorded actions during the visibility probe, with the mutation applied only to the primary branch. The full primary rollout runs to the official horizon. The nominal control is used around onset, so a consumer should not expect a second complete nominal simulation movie. [Branch timing, counterfactual and rendering](../../evert/evert_disturbance_v2/worker.py)

## Read the example as a hybrid trajectory

A full trajectory has `T` observation frames and `T−1` transitions. For frames earlier than `B`, read the official MP4s using the referenced camera files and presentation timestamps. From `B` onward, read the simulated HDF5 suffix using local index `i−B`. The right agent and wrist views are rendered from the same simulator state at native 256×256 RGB. HDF5 records their per-frame state hashes, camera poses and intrinsics. A standalone suffix or an exported example video omits information needed to reconstruct the training input. [Hybrid writer](../../evert/evert_disturbance_v2/worker.py) · [Loader readback evidence](evidence/2026-12-05/loader_readback.json)

| Record | How to interpret it |
| --- | --- |
| `state[i]`, `action[i]`, `embodied_state[i]` | A 16-dimensional observation at frame `i`, the recorded 12-dimensional action for `i → i+1`, and a 26-dimensional representation built from observations and actions. The final observation has no outgoing action. |
| `frame_origin`, `provenance_transition_valid` | The switch from official to simulated frames is explicit. When `B > 0`, exclude transition `B−1 → B` from supervised windows. |
| `camera_suffix/{agent,wrist}` | Use both views for a fused-visible-onset experiment. A wrist-only change can be absent from the right view. View-specific experiments can use the corresponding per-camera targets and masks. |
| `PHYSICAL_READBACK.json` and split manifest | A manifest entry binds an artifact hash and an independent proof hash to an episode, parent, recipe and split. Check both when reproducing an archived result. |

## Interpret the supervision

A visual positive starts when the target's change becomes measurable in at least one view. Within a bounded probe, the writer compares disturbed and nominal RGB frames over the union of their target segmentation masks. The first threshold crossing in each view defines a per-camera onset. The earlier available crossing defines the fused onset. A candidate without a confirmed crossing within the probe is rejected. This selection favors observable interventions, so detector performance on admitted examples cannot establish coverage of all physical changes. [Onset evidence and supervision masks](../../evert/evert_disturbance_v2/worker.py)

Labels index transitions between observations. If the earliest visible change appears in frame `F`, onset is transition `F−1`. The generator labels up to `positive_transitions` consecutive transitions starting there, stopping at the trajectory boundary. The archived configuration uses four. Eligible pre-injection manipulation transitions provide negatives. Read the supervision-valid mask to distinguish confirmed negatives from unknown transitions whose stored label is zero. Physical recovery time, the duration of an inconsistency and task success require separate evidence. [Archive label and valid-mask evidence](evidence/2026-12-05/quality_summary.selected.json)

## Design a reproducible experiment

For detection, a useful comparison holds the parent and task splits fixed and measures right-only, wrist-only and dual-view performance with explicitly named targets. Report the number of known positive and negative endpoints, the number of distinct onset events sampled, and detection delay relative to the first visible transition. Keep UNKNOWN masked and disallow windows crossing the provenance seam or a subtask boundary. In the archived K=8 all-start audit, stride 1 included all 2,358 exact onsets. A subtask-anchored stride of 16 included only 39. Report the sampling anchor and stride alongside each metric. [Loader and sampling evidence](evidence/2026-12-05/README.md)

For independent regeneration, retain the official source hashes, task definition, split owners, recipe, effective per-job configuration, simulator and controller versions, and the generator files' hashes. The parent and recipe fingerprints include the resolved source path. If relocating the source tree, record the path mapping and compare official file hashes before matching IDs. Recompute readback and format validation for the new artifact. Multiple interventions on one parent are correlated and must remain in the same split. The existing validator serializes publication, deduplicates recipes and enforces task ownership and parent separation. [Admission implementation](../../evert/evert_disturbance_v2/admission.py) · [Artifact checks](../../evert/evert_disturbance_v2/validate.py)
