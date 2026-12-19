# Motor haritası

Bu belge `scripts/` altındaki her dosyanın türünü, yükleyen cepheyi ve cepheye alınan adın tanım yerini verir.
Kaynak `scripts/engines.py` tarar; elle satır eklenmez. Güncellemek: `python3 scripts/engines.py --write`.
Denetim: `python3 scripts/engines.py --check`. İç yapı özeti [internals.md](internals.md) belgesindedir.

Yeni extract bu harita güncellenmeden açılmaz. İz sürmek için önce tanım dosyasına bakılır; cephe komut yüzeyidir.

## Özet

- Script: 139
- Üst cephe: 9
- İç içe cephe: 1
- Extract: 112
- Bağımsız: 16
- Envanter: 1
- İki hop (`_host()._lay()` + `_host()._am()`): 0

## Konak hop

| Çağrı | Adet |
|---|---|
| `_host()._lay()` | 0 |
| `_host()._am()` | 0 |
| `_lay()` | 726 |
| `_am()` | 560 |
| `_ns()` | 534 |
| `_host()` | 2 |
| `_gb()` | 234 |
| `_af()` | 107 |
| `_pl()` | 268 |
| `_lm()` | 33 |
| `_dm()` | 148 |

## Türler

| Tür | Anlamı |
|---|---|
| üst cephe | Komut ya da motor yüzeyi; gövde dosyalarını yükler, aynı adları verir |
| iç içe cephe | Bir cephenin extract'i; kendisi de gövde yükler. Çağrı iki hop sürebilir |
| extract | Cephe `_take` / `bind` ile yükler; tanım buradadır |
| bağımsız | Tek dosya motor, koruma ya da araç; cephe bütün olarak yükleyebilir |
| envanter | Bu haritayı üretir |

## Dosyalar

| Dosya | Tür | Satır | Yükleyen | Yüklediği |
|---|---|---|---|---|
| `afauth.py` | extract | 118 | `archfacts.py` | — |
| `afcard.py` | extract | 455 | `archfacts.py` | — |
| `afentry.py` | extract | 73 | `archfacts.py` | — |
| `afreview.py` | extract | 276 | `archfacts.py` | — |
| `afrun.py` | extract | 113 | `archfacts.py` | — |
| `afsuite.py` | extract | 83 | `archfacts.py` | — |
| `aftest.py` | extract | 166 | `archfacts.py` | — |
| `afwrite.py` | extract | 91 | `archfacts.py` | — |
| `amproj.py` | extract | 447 | `archmap.py` | — |
| `anchor.py` | extract | 366 | `archmap.py` | — |
| `apischema.py` | extract | 158 | `archmap.py` | — |
| `apps.py` | extract | 263 | `layout.py` | — |
| `archaudit.py` | bağımsız | 365 | `layout.py` | — |
| `archfacts.py` | üst cephe | 112 | `layout.py` | `afauth.py`, `afcard.py`, `afentry.py`, `afreview.py`, `afrun.py`, `afsuite.py`, `aftest.py`, `afwrite.py` |
| `archmap.py` | üst cephe | 343 | `layout.py` | `amproj.py`, `anchor.py`, `apischema.py`, `baseline.py`, `claims.py`, `dent.py`, `dflow.py`, `dguess.py`, `flowcheck.py`, `flowload.py`, `flowmigrate.py`, `flowview.py`, `gates.py`, `graph.py`, `impact.py`, `lookup.py`, `routes.py`, `stout.py`, `stsync.py`, `stwalk.py`, `testrun.py` |
| `baseline.py` | extract | 35 | `archmap.py` | — |
| `check.py` | extract | 296 | `layout.py` | — |
| `claims.py` | extract | 124 | `archmap.py` | — |
| `cli.py` | extract | 494 | `layout.py` | — |
| `client.py` | extract | 190 | `rules.py` | — |
| `content.py` | extract | 325 | `rules.py` | — |
| `contracts.py` | extract | 237 | `rules.py` | — |
| `data.py` | extract | 484 | `layout.py` | — |
| `datamodel.py` | üst cephe | 132 | `layout.py` | `dmdiff.py`, `dmnosql.py`, `dmsql.py`, `dmyaml.py` |
| `decisions.py` | bağımsız | 274 | `layout.py` | — |
| `dent.py` | extract | 263 | `archmap.py` | — |
| `deploy.py` | extract | 207 | `layout.py` | — |
| `deploymap.py` | üst cephe | 286 | `layout.py` | `dmcheck.py`, `dmread.py`, `dmskel.py`, `dmspec.py`, `dmsug.py`, `dmsvc.py` |
| `dflow.py` | extract | 237 | `archmap.py` | — |
| `dguess.py` | extract | 142 | `archmap.py` | — |
| `discoasis.py` | extract | 190 | `discover.py` | — |
| `discocli.py` | extract | 237 | `discover.py` | — |
| `discodec.py` | extract | 121 | `discover.py` | — |
| `discograph.py` | extract | 145 | `discover.py` | — |
| `discogroups.py` | extract | 229 | `discover.py` | — |
| `discoinv.py` | extract | 226 | `discover.py` | — |
| `discoio.py` | extract | 90 | `discover.py` | — |
| `discomap.py` | extract | 270 | `discover.py` | — |
| `discoreport.py` | extract | 238 | `discover.py` | — |
| `discoroles.py` | extract | 119 | `discover.py` | — |
| `discoroots.py` | extract | 132 | `discover.py` | — |
| `discover.py` | üst cephe | 110 | `nsengine.py` | `discoasis.py`, `discocli.py`, `discodec.py`, `discograph.py`, `discogroups.py`, `discoinv.py`, `discoio.py`, `discomap.py`, `discoreport.py`, `discoroles.py`, `discoroots.py` |
| `dmcheck.py` | extract | 195 | `deploymap.py` | — |
| `dmdiff.py` | extract | 224 | `datamodel.py` | — |
| `dmnosql.py` | extract | 292 | `datamodel.py` | — |
| `dmread.py` | extract | 174 | `deploymap.py` | — |
| `dmskel.py` | extract | 124 | `deploymap.py` | — |
| `dmspec.py` | extract | 196 | `deploymap.py` | — |
| `dmsql.py` | extract | 171 | `datamodel.py` | — |
| `dmsug.py` | extract | 155 | `deploymap.py` | — |
| `dmsvc.py` | extract | 157 | `deploymap.py` | — |
| `dmyaml.py` | extract | 166 | `datamodel.py` | — |
| `engines.py` | envanter | 409 | — | — |
| `envfile.py` | bağımsız | 218 | `nsengine.py` | — |
| `flowcheck.py` | extract | 170 | `archmap.py` | — |
| `flowload.py` | extract | 81 | `archmap.py` | — |
| `flowmigrate.py` | extract | 133 | `archmap.py` | — |
| `flowview.py` | extract | 107 | `archmap.py` | — |
| `gates.py` | extract | 166 | `archmap.py` | — |
| `gbdecide.py` | extract | 101 | `guard_bash.py` | — |
| `gbdeploy.py` | extract | 288 | `guard_bash.py` | — |
| `gbenv.py` | extract | 211 | `guard_bash.py` | — |
| `gbrun.py` | extract | 224 | `guard_bash.py` | — |
| `gbsecret.py` | extract | 188 | `guard_bash.py` | — |
| `gbseg.py` | extract | 211 | `guard_bash.py` | — |
| `gbsplit.py` | extract | 145 | `guard_bash.py` | — |
| `gbtest.py` | extract | 373 | `guard_bash.py` | — |
| `graph.py` | extract | 152 | `archmap.py` | — |
| `guard_bash.py` | üst cephe | 123 | — | `gbdecide.py`, `gbdeploy.py`, `gbenv.py`, `gbrun.py`, `gbsecret.py`, `gbseg.py`, `gbsplit.py`, `gbtest.py` |
| `guard_read.py` | bağımsız | 104 | — | — |
| `guard_scope.py` | bağımsız | 164 | — | — |
| `hostbind.py` | bağımsız | 86 | — | — |
| `impact.py` | extract | 249 | `archmap.py` | — |
| `imports.py` | extract | 198 | `rules.py` | — |
| `issue.py` | bağımsız | 488 | `nsengine.py` | — |
| `layout.py` | üst cephe | 736 | `bin/nightshift` | `apps.py`, `archaudit.py`, `archfacts.py`, `archmap.py`, `check.py`, `cli.py`, `data.py`, `datamodel.py`, `decisions.py`, `deploy.py`, `deploymap.py`, `libmap.py`, `libtree.py`, `migrate.py`, `mutate.py`, `openapi.py`, `reqs.py`, `requirements.py`, `resources.py`, `rules.py`, `scinit.py`, `scown.py`, `sctpl.py`, `system.py`, `uimap.py`, `vcode.py`, `vgate.py`, `vsurf.py` |
| `libmap.py` | üst cephe | 103 | `layout.py` | `lmeng.py`, `lmlayer.py`, `lmport.py`, `lmpure.py` |
| `libtree.py` | bağımsız | 203 | `layout.py` | — |
| `lint.py` | bağımsız | 65 | — | — |
| `lmeng.py` | extract | 154 | `libmap.py` | — |
| `lmlayer.py` | extract | 156 | `libmap.py` | — |
| `lmport.py` | extract | 135 | `libmap.py` | — |
| `lmpure.py` | extract | 179 | `libmap.py` | — |
| `lookup.py` | extract | 177 | `archmap.py` | — |
| `migrate.py` | extract | 296 | `layout.py` | — |
| `migrations.py` | extract | 256 | `rules.py` | — |
| `mutate.py` | extract | 213 | `layout.py` | — |
| `nsarchive.py` | extract | 274 | `bin/nightshift` | — |
| `nscli.py` | extract | 153 | `bin/nightshift` | — |
| `nsclose.py` | extract | 411 | `bin/nightshift` | — |
| `nsdecide.py` | extract | 351 | `bin/nightshift` | — |
| `nsdigest.py` | extract | 175 | `bin/nightshift` | — |
| `nsengine.py` | extract | 129 | `bin/nightshift` | `discover.py`, `envfile.py`, `issue.py`, `shape.py` |
| `nsgate.py` | extract | 201 | `bin/nightshift` | — |
| `nslife.py` | extract | 189 | `bin/nightshift` | — |
| `nsnext.py` | extract | 293 | `bin/nightshift` | — |
| `nsopen.py` | extract | 294 | `bin/nightshift` | — |
| `nsplan.py` | extract | 142 | `bin/nightshift` | — |
| `nsproject.py` | extract | 391 | `bin/nightshift` | — |
| `nsrisk.py` | extract | 144 | `bin/nightshift` | — |
| `nsyaml.py` | extract | 222 | `bin/nightshift` | — |
| `openapi.py` | bağımsız | 68 | `layout.py` | — |
| `placement.py` | extract | 115 | `rules.py` | — |
| `plan.py` | üst cephe | 91 | `bin/nightshift` | `planbacklog.py`, `planboard.py`, `plancard.py`, `plancheck.py`, `plancli.py`, `plangaps.py`, `plangate.py`, `planscope.py`, `planstore.py`, `plansuite.py`, `plansurface.py`, `plantask.py`, `plantouch.py`, `planview.py`, `planwrite.py` |
| `planbacklog.py` | extract | 174 | `plan.py` | — |
| `planboard.py` | extract | 368 | `plan.py` | — |
| `plancard.py` | extract | 249 | `plan.py` | — |
| `plancheck.py` | extract | 181 | `plan.py` | — |
| `plancli.py` | extract | 386 | `plan.py` | — |
| `plangaps.py` | extract | 323 | `plan.py` | — |
| `plangate.py` | extract | 355 | `plan.py` | — |
| `planscope.py` | extract | 237 | `plan.py` | — |
| `planstore.py` | extract | 248 | `plan.py` | — |
| `plansuite.py` | extract | 196 | `plan.py` | — |
| `plansurface.py` | extract | 112 | `plan.py` | — |
| `plantask.py` | extract | 365 | `plan.py` | — |
| `plantouch.py` | extract | 321 | `plan.py` | — |
| `planview.py` | extract | 303 | `plan.py` | — |
| `planwrite.py` | extract | 128 | `plan.py` | — |
| `reqs.py` | extract | 417 | `layout.py` | — |
| `requirements.py` | bağımsız | 281 | `layout.py` | — |
| `resources.py` | bağımsız | 272 | `layout.py` | — |
| `routes.py` | extract | 194 | `archmap.py` | — |
| `rules.py` | iç içe cephe | 210 | `layout.py` | `client.py`, `content.py`, `contracts.py`, `imports.py`, `migrations.py`, `placement.py`, `surface.py` |
| `scinit.py` | extract | 315 | `layout.py` | — |
| `scown.py` | extract | 352 | `layout.py` | — |
| `sctpl.py` | extract | 285 | `layout.py` | — |
| `session_context.py` | bağımsız | 116 | — | — |
| `shape.py` | bağımsız | 242 | `nsengine.py` | — |
| `stout.py` | extract | 325 | `archmap.py` | — |
| `stsync.py` | extract | 128 | `archmap.py` | — |
| `stwalk.py` | extract | 180 | `archmap.py` | — |
| `surface.py` | extract | 392 | `rules.py` | — |
| `system.py` | bağımsız | 414 | `layout.py` | — |
| `testrun.py` | extract | 107 | `archmap.py` | — |
| `uimap.py` | bağımsız | 498 | `layout.py` | — |
| `vcode.py` | extract | 276 | `layout.py` | — |
| `vgate.py` | extract | 144 | `layout.py` | — |
| `vsurf.py` | extract | 122 | `layout.py` | — |

## Cepheler

### `archfacts.py`

Tür: üst cephe. Satır: 112.
Yükleyen: `layout.py`.
Gövde: `afauth.py`, `afcard.py`, `afentry.py`, `afreview.py`, `afrun.py`, `afsuite.py`, `aftest.py`, `afwrite.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `_segments` | `aftest.py` | `aftest.py` |
| `_path_match` | `aftest.py` | `aftest.py` |
| `test_files` | `aftest.py` | `aftest.py` |
| `_names` | `aftest.py` | `aftest.py` |
| `attr_types` | `aftest.py` | `aftest.py` |
| `_helpers` | `aftest.py` | `aftest.py` |
| `_test_funcs` | `aftest.py` | `aftest.py` |
| `op_tests` | `aftest.py` | `aftest.py` |
| `entry_tests` | `aftest.py` | `aftest.py` |
| `auth_of` | `afentry.py` | `afentry.py` |
| `flow_of` | `afentry.py` | `afentry.py` |
| `entries_doc` | `afentry.py` | `afentry.py` |
| `EVIDENCE` | `afauth.py` | `afauth.py` |
| `middleware` | `afauth.py` | `afauth.py` |
| `_const` | `afauth.py` | `afauth.py` |
| `auth_doc` | `afauth.py` | `afauth.py` |
| `tests_doc` | `afsuite.py` | `afsuite.py` |
| `split_verified` | `afsuite.py` | `afsuite.py` |
| `run_kind` | `afsuite.py` | `afsuite.py` |
| `QUEUE` | `afrun.py` | `afrun.py` |
| `WAKE` | `afrun.py` | `afrun.py` |
| `_words` | `afrun.py` | `afrun.py` |
| `runtime_doc` | `afrun.py` | `afrun.py` |
| `PKG_DIR` | `afcard.py` | `afcard.py` |
| `CARD_LAYERS` | `afcard.py` | `afcard.py` |
| `HUMAN` | `afcard.py` | `afcard.py` |
| `OPS_CAP` | `afcard.py` | `afcard.py` |
| `card_path` | `afcard.py` | `afcard.py` |
| `packages` | `afcard.py` | `afcard.py` |
| `_pkg_mods` | `afcard.py` | `afcard.py` |
| `package_hash` | `afcard.py` | `afcard.py` |
| `_flow_bytes` | `afcard.py` | `afcard.py` |
| `_legacy_package_hash` | `afcard.py` | `afcard.py` |
| `_stdlib` | `afcard.py` | `afcard.py` |
| `_externals` | `afcard.py` | `afcard.py` |
| `LOCKS` | `afcard.py` | `afcard.py` |
| `IMPORT_AS` | `afcard.py` | `afcard.py` |
| `versions` | `afcard.py` | `afcard.py` |
| `with_version` | `afcard.py` | `afcard.py` |
| `_raises` | `afcard.py` | `afcard.py` |
| `users_of` | `afcard.py` | `afcard.py` |
| `_outside_refs` | `afcard.py` | `afcard.py` |
| `_flow_calls` | `afcard.py` | `afcard.py` |
| `_kind` | `afcard.py` | `afcard.py` |
| `_ports` | `afcard.py` | `afcard.py` |
| `load_card` | `afcard.py` | `afcard.py` |
| `_flow` | `afcard.py` | `afcard.py` |
| `_flow_key` | `afcard.py` | `afcard.py` |
| `concepts_block` | `afcard.py` | `afcard.py` |
| `lib_block` | `afcard.py` | `afcard.py` |
| `package_card` | `afcard.py` | `afcard.py` |
| `surface_ops` | `afcard.py` | `afcard.py` |
| `_abstract` | `afcard.py` | `afcard.py` |
| `_base` | `afcard.py` | `afcard.py` |
| `surface_tests` | `afcard.py` | `afcard.py` |
| `review_states` | `afcard.py` | `afcard.py` |
| `REVIEWS` | `afreview.py` | `afreview.py` |
| `FLOW_STATES` | `afreview.py` | `afreview.py` |
| `HASH_SKIP` | `afreview.py` | `afreview.py` |
| `DESCRIBE` | `afreview.py` | `afreview.py` |
| `_behaviour_legacy` | `afreview.py` | `afreview.py` |
| `_behaviour` | `afreview.py` | `afreview.py` |
| `change_kind` | `afreview.py` | `afreview.py` |
| `UNBOUND` | `afreview.py` | `afreview.py` |
| `_bound` | `afreview.py` | `afreview.py` |
| `rebound_tests` | `afreview.py` | `afreview.py` |
| `tests_only` | `afreview.py` | `afreview.py` |
| `bound_only` | `afreview.py` | `afreview.py` |
| `described_only` | `afreview.py` | `afreview.py` |
| `_code_dump` | `afreview.py` | `afreview.py` |
| `flow_hash` | `afreview.py` | `afreview.py` |
| `LINE_BREAKS` | `afreview.py` | `afreview.py` |
| `load_reviews` | `afreview.py` | `afreview.py` |
| `record_review` | `afreview.py` | `afreview.py` |
| `rehash_reviews` | `afreview.py` | `afreview.py` |
| `_write_reviews` | `afreview.py` | `afreview.py` |
| `flow_review_states` | `afreview.py` | `afreview.py` |
| `approve` | `afreview.py` | `afreview.py` |
| `build` | `afwrite.py` | `afwrite.py` |
| `write` | `afwrite.py` | `afwrite.py` |
| `_CODE_LINE` | `afwrite.py` | `afwrite.py` |
| `_CONCEPTS` | `afwrite.py` | `afwrite.py` |
| `_concepts_shape` | `afwrite.py` | `afwrite.py` |
| `_no_lines` | `afwrite.py` | `afwrite.py` |
| `drift` | `afwrite.py` | `afwrite.py` |

### `archmap.py`

Tür: üst cephe. Satır: 343.
Yükleyen: `layout.py`.
Gövde: `amproj.py`, `anchor.py`, `apischema.py`, `baseline.py`, `claims.py`, `dent.py`, `dflow.py`, `dguess.py`, `flowcheck.py`, `flowload.py`, `flowmigrate.py`, `flowview.py`, `gates.py`, `graph.py`, `impact.py`, `lookup.py`, `routes.py`, `stout.py`, `stsync.py`, `stwalk.py`, `testrun.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `ENV_DOWN` | `testrun.py` | `testrun.py` |
| `SECTION` | `testrun.py` | `testrun.py` |
| `ASSERTED` | `testrun.py` | `testrun.py` |
| `_env_line` | `testrun.py` | `testrun.py` |
| `env_down` | `testrun.py` | `testrun.py` |
| `ENDPOINT` | `testrun.py` | `testrun.py` |
| `SOURCE_EXT` | `testrun.py` | `testrun.py` |
| `KNOWN_PORTS` | `testrun.py` | `testrun.py` |
| `endpoints` | `testrun.py` | `testrun.py` |
| `run_tests` | `testrun.py` | `testrun.py` |
| `BROKEN` | `testrun.py` | `testrun.py` |
| `run_broken` | `testrun.py` | `testrun.py` |
| `_q` | `testrun.py` | `testrun.py` |
| `_doc_lines` | `graph.py` | `graph.py` |
| `code_line_set` | `graph.py` | `graph.py` |
| `code_lines` | `graph.py` | `graph.py` |
| `_span` | `graph.py` | `graph.py` |
| `_sccs` | `graph.py` | `graph.py` |
| `_cycle_path` | `graph.py` | `graph.py` |
| `_type_only` | `graph.py` | `graph.py` |
| `_internal_edges` | `graph.py` | `graph.py` |
| `service_cycles` | `graph.py` | `graph.py` |
| `SEGMENT` | `flowload.py` | `flowload.py` |
| `flow_file_parts` | `flowload.py` | `flowload.py` |
| `flow_file_of` | `flowload.py` | `flowload.py` |
| `load_flows` | `flowload.py` | `flowload.py` |
| `flow_file_warnings` | `flowload.py` | `flowload.py` |
| `_TOP_KEY` | `flowmigrate.py` | `flowmigrate.py` |
| `_OLD_ID_END` | `flowmigrate.py` | `flowmigrate.py` |
| `_split_old_flows` | `flowmigrate.py` | `flowmigrate.py` |
| `migrate_flows` | `flowmigrate.py` | `flowmigrate.py` |
| `baseline_key` | `baseline.py` | `baseline.py` |
| `load_baseline` | `baseline.py` | `baseline.py` |
| `write_baseline` | `baseline.py` | `baseline.py` |
| `_TYPING_LOWER` | `apischema.py` | `apischema.py` |
| `_type_members` | `apischema.py` | `apischema.py` |
| `_field_call` | `apischema.py` | `apischema.py` |
| `_has_default` | `apischema.py` | `apischema.py` |
| `_wire_name` | `apischema.py` | `apischema.py` |
| `_schema_fields` | `apischema.py` | `apischema.py` |
| `published` | `apischema.py` | `apischema.py` |
| `schema_breaks` | `apischema.py` | `apischema.py` |
| `CLAIM_CALLS` | `claims.py` | `claims.py` |
| `CONDITIONAL_SKIPS` | `claims.py` | `claims.py` |
| `_call_name` | `claims.py` | `claims.py` |
| `_skips` | `claims.py` | `claims.py` |
| `_claim_helpers` | `claims.py` | `claims.py` |
| `_claims` | `claims.py` | `claims.py` |
| `_test_claims` | `claims.py` | `claims.py` |
| `test_changes` | `claims.py` | `claims.py` |
| `_test_bodies` | `claims.py` | `claims.py` |
| `_ann_type` | `stout.py` | `stout.py` |
| `_ann_type_raw` | `stout.py` | `stout.py` |
| `_class_fields` | `stout.py` | `stout.py` |
| `_chain` | `stout.py` | `stout.py` |
| `_code_of` | `stout.py` | `stout.py` |
| `step_target` | `stout.py` | `stout.py` |
| `Outline` | `stout.py` | `stout.py` |
| `_doc` | `stwalk.py` | `stwalk.py` |
| `_short` | `stwalk.py` | `stwalk.py` |
| `Steps` | `stwalk.py` | `stwalk.py` |
| `_calls` | `stsync.py` | `stsync.py` |
| `step_matches` | `stsync.py` | `stsync.py` |
| `match_steps` | `stsync.py` | `stsync.py` |
| `synced_steps` | `stsync.py` | `stsync.py` |
| `sync_flow_text` | `stsync.py` | `stsync.py` |
| `step_text` | `stsync.py` | `stsync.py` |
| `find_method` | `stsync.py` | `stsync.py` |
| `flow_code_concept` | `stsync.py` | `stsync.py` |
| `module_const` | `routes.py` | `routes.py` |
| `routes` | `routes.py` | `routes.py` |
| `match_route` | `routes.py` | `routes.py` |
| `test_index` | `routes.py` | `routes.py` |
| `tests_root` | `routes.py` | `routes.py` |
| `node_id` | `routes.py` | `routes.py` |
| `mirror_dirs` | `routes.py` | `routes.py` |
| `error_codes` | `routes.py` | `routes.py` |
| `owners` | `routes.py` | `routes.py` |
| `owns_violations` | `routes.py` | `routes.py` |
| `flow_place_warnings` | `flowcheck.py` | `flowcheck.py` |
| `_no_descriptions` | `flowcheck.py` | `flowcheck.py` |
| `schema_problems` | `flowcheck.py` | `flowcheck.py` |
| `covered` | `flowcheck.py` | `flowcheck.py` |
| `present` | `flowcheck.py` | `flowcheck.py` |
| `full_entry_owned` | `flowcheck.py` | `flowcheck.py` |
| `chain_order` | `anchor.py` | `anchor.py` |
| `entry_map` | `anchor.py` | `anchor.py` |
| `FLOW_CAP` | `anchor.py` | `anchor.py` |
| `_infra_kinds` | `anchor.py` | `anchor.py` |
| `concept_map` | `anchor.py` | `anchor.py` |
| `_max_lines` | `anchor.py` | `anchor.py` |
| `concept_lines` | `anchor.py` | `anchor.py` |
| `anchor` | `anchor.py` | `anchor.py` |
| `lib_anchor` | `anchor.py` | `anchor.py` |
| `am_self` | `anchor.py` | `anchor.py` |
| `FLOW_PARTS` | `flowview.py` | `flowview.py` |
| `_flat` | `flowview.py` | `flowview.py` |
| `flow_view` | `flowview.py` | `flowview.py` |
| `_follow_depends` | `dent.py` | `dent.py` |
| `_depends_names` | `dent.py` | `dent.py` |
| `_alias_depends` | `dent.py` | `dent.py` |
| `_guards` | `dent.py` | `dent.py` |
| `_targets` | `dent.py` | `dent.py` |
| `cli_entries` | `dent.py` | `dent.py` |
| `worker_entries` | `dent.py` | `dent.py` |
| `unit_entries` | `dent.py` | `dent.py` |
| `find_service_method` | `dent.py` | `dent.py` |
| `entries` | `dent.py` | `dent.py` |
| `entry_feature` | `dent.py` | `dent.py` |
| `_do_text` | `dflow.py` | `dflow.py` |
| `_concept` | `dflow.py` | `dflow.py` |
| `draft` | `dflow.py` | `dflow.py` |
| `draft_files` | `dflow.py` | `dflow.py` |
| `_all_test_words` | `dflow.py` | `dflow.py` |
| `_path_tests` | `dflow.py` | `dflow.py` |
| `_branch_tests` | `dflow.py` | `dflow.py` |
| `_pick` | `dflow.py` | `dflow.py` |
| `_draft_flow` | `dflow.py` | `dflow.py` |
| `_tests_feature` | `dflow.py` | `dflow.py` |
| `_guess_entry` | `dguess.py` | `dguess.py` |
| `_test_words` | `dguess.py` | `dguess.py` |
| `_code_entries` | `dguess.py` | `dguess.py` |
| `entry_errors` | `dguess.py` | `dguess.py` |
| `served_errors` | `dguess.py` | `dguess.py` |
| `_code_values` | `dguess.py` | `dguess.py` |
| `branch_values` | `dguess.py` | `dguess.py` |
| `_guess_test` | `dguess.py` | `dguess.py` |
| `ORDER` | `impact.py` | `impact.py` |
| `plan` | `impact.py` | `impact.py` |
| `changed_files` | `impact.py` | `impact.py` |
| `_signatures` | `impact.py` | `impact.py` |
| `_class_shape` | `impact.py` | `impact.py` |
| `_arrow` | `impact.py` | `impact.py` |
| `base_index` | `impact.py` | `impact.py` |
| `op_signatures` | `impact.py` | `impact.py` |
| `base_reader` | `impact.py` | `impact.py` |
| `base_rels` | `impact.py` | `impact.py` |
| `src_pkgs` | `impact.py` | `impact.py` |
| `impact` | `impact.py` | `impact.py` |
| `_whole_suite` | `impact.py` | `impact.py` |
| `_dedupe` | `impact.py` | `impact.py` |
| `flow_changes` | `gates.py` | `gates.py` |
| `_AF` | `gates.py` | `gates.py` |
| `_archfacts` | `gates.py` | `gates.py` |
| `newly_bound` | `gates.py` | `gates.py` |
| `contract_changes` | `gates.py` | `gates.py` |
| `_sig` | `lookup.py` | `lookup.py` |
| `_named` | `lookup.py` | `lookup.py` |
| `_class_lines` | `lookup.py` | `lookup.py` |
| `CAP` | `lookup.py` | `lookup.py` |
| `api` | `lookup.py` | `lookup.py` |
| `_api` | `lookup.py` | `lookup.py` |
| `find` | `lookup.py` | `lookup.py` |
| `errors_of` | `lookup.py` | `lookup.py` |

### `datamodel.py`

Tür: üst cephe. Satır: 132.
Yükleyen: `layout.py`.
Gövde: `dmdiff.py`, `dmnosql.py`, `dmsql.py`, `dmyaml.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `read` | `dmyaml.py` | `dmyaml.py` |
| `entities` | `dmyaml.py` | `dmyaml.py` |
| `entity_line` | `dmyaml.py` | `dmyaml.py` |
| `keys_of` | `dmyaml.py` | `dmyaml.py` |
| `owns` | `dmyaml.py` | `dmyaml.py` |
| `problems` | `dmyaml.py` | `dmyaml.py` |
| `_name` | `dmsql.py` | `dmsql.py` |
| `_kw` | `dmsql.py` | `dmsql.py` |
| `_const` | `dmsql.py` | `dmsql.py` |
| `_expr` | `dmsql.py` | `dmsql.py` |
| `_unwrap` | `dmsql.py` | `dmsql.py` |
| `_tablename` | `dmsql.py` | `dmsql.py` |
| `_classes` | `dmsql.py` | `dmsql.py` |
| `_enums` | `dmsql.py` | `dmsql.py` |
| `_base_chain` | `dmsql.py` | `dmsql.py` |
| `code_tables` | `dmsql.py` | `dmsql.py` |
| `_ann_names` | `dmnosql.py` | `dmnosql.py` |
| `_doc_unwrap` | `dmnosql.py` | `dmnosql.py` |
| `_doc_field` | `dmnosql.py` | `dmnosql.py` |
| `_index_keys` | `dmnosql.py` | `dmnosql.py` |
| `code_collections` | `dmnosql.py` | `dmnosql.py` |
| `_read_body` | `dmnosql.py` | `dmnosql.py` |
| `_unread` | `dmnosql.py` | `dmnosql.py` |
| `_enum` | `dmnosql.py` | `dmnosql.py` |
| `_field` | `dmnosql.py` | `dmnosql.py` |
| `_word` | `dmnosql.py` | `dmnosql.py` |
| `draft` | `dmdiff.py` | `dmdiff.py` |
| `match` | `dmdiff.py` | `dmdiff.py` |
| `diff` | `dmdiff.py` | `dmdiff.py` |

### `deploymap.py`

Tür: üst cephe. Satır: 286.
Yükleyen: `layout.py`.
Gövde: `dmcheck.py`, `dmread.py`, `dmskel.py`, `dmspec.py`, `dmsug.py`, `dmsvc.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `_walk` | `dmread.py` | `dmread.py` |
| `app_role` | `dmread.py` | `dmread.py` |
| `role_scripts` | `dmread.py` | `dmread.py` |
| `roles_defined` | `dmread.py` | `dmread.py` |
| `db_warnings` | `dmread.py` | `dmread.py` |
| `env_reads` | `dmread.py` | `dmread.py` |
| `example_keys` | `dmread.py` | `dmread.py` |
| `drift_warnings` | `dmread.py` | `dmread.py` |
| `_read` | `dmread.py` | `dmread.py` |
| `parse_spec` | `dmspec.py` | `dmspec.py` |
| `required` | `dmspec.py` | `dmspec.py` |
| `purpose` | `dmspec.py` | `dmspec.py` |
| `is_deploy_file` | `dmspec.py` | `dmspec.py` |
| `classify` | `dmspec.py` | `dmspec.py` |
| `kebab` | `dmsug.py` | `dmsug.py` |
| `suggest` | `dmsug.py` | `dmsug.py` |
| `suggest_workflow` | `dmsug.py` | `dmsug.py` |
| `files` | `dmsug.py` | `dmsug.py` |
| `guess` | `dmsug.py` | `dmsug.py` |
| `tracked` | `dmsug.py` | `dmsug.py` |
| `p4_text` | `dmsug.py` | `dmsug.py` |
| `secret_files` | `dmsug.py` | `dmsug.py` |
| `check` | `dmcheck.py` | `dmcheck.py` |
| `collapse_seed` | `dmcheck.py` | `dmcheck.py` |
| `group_moves` | `dmcheck.py` | `dmcheck.py` |
| `_not_deployed` | `dmcheck.py` | `dmcheck.py` |
| `_head` | `dmcheck.py` | `dmcheck.py` |
| `_hints` | `dmcheck.py` | `dmcheck.py` |
| `_name_lone_site` | `dmcheck.py` | `dmcheck.py` |
| `moves` | `dmcheck.py` | `dmcheck.py` |
| `move_conflicts` | `dmcheck.py` | `dmcheck.py` |
| `commands` | `dmcheck.py` | `dmcheck.py` |
| `skeleton` | `dmskel.py` | `dmskel.py` |
| `block_text` | `dmskel.py` | `dmskel.py` |
| `key_line` | `dmskel.py` | `dmskel.py` |
| `block_span` | `dmskel.py` | `dmskel.py` |
| `set_block` | `dmskel.py` | `dmskel.py` |
| `app_dir_ok` | `dmskel.py` | `dmskel.py` |
| `detect_apps` | `dmskel.py` | `dmskel.py` |
| `_port` | `dmsvc.py` | `dmsvc.py` |
| `_nocomment` | `dmsvc.py` | `dmsvc.py` |
| `services_in` | `dmsvc.py` | `dmsvc.py` |
| `test_services` | `dmsvc.py` | `dmsvc.py` |
| `services_for_port` | `dmsvc.py` | `dmsvc.py` |

### `discover.py`

Tür: üst cephe. Satır: 110.
Yükleyen: `nsengine.py`.
Gövde: `discoasis.py`, `discocli.py`, `discodec.py`, `discograph.py`, `discogroups.py`, `discoinv.py`, `discoio.py`, `discomap.py`, `discoreport.py`, `discoroles.py`, `discoroots.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `wdir` | `discoio.py` | `discoio.py` |
| `save` | `discoio.py` | `discoio.py` |
| `load` | `discoio.py` | `discoio.py` |
| `repo_files` | `discoio.py` | `discoio.py` |
| `norm` | `discoio.py` | `discoio.py` |
| `first_line` | `discoio.py` | `discoio.py` |
| `DECISIONS` | `discodec.py` | `discodec.py` |
| `JSTR` | `discodec.py` | `discodec.py` |
| `_layout` | `discodec.py` | `discodec.py` |
| `decision_rows` | `discodec.py` | `discodec.py` |
| `load_answers` | `discodec.py` | `discodec.py` |
| `DecisionsError` | `discodec.py` | `discodec.py` |
| `write_decisions` | `discodec.py` | `discodec.py` |
| `deps_of` | `discoroots.py` | `discoroots.py` |
| `stage_roots` | `discoroots.py` | `discoroots.py` |
| `code_only_roots` | `discoroots.py` | `discoroots.py` |
| `python_source_root` | `discoroots.py` | `discoroots.py` |
| `ann` | `discoinv.py` | `discoinv.py` |
| `params` | `discoinv.py` | `discoinv.py` |
| `body_facts` | `discoinv.py` | `discoinv.py` |
| `module_name` | `discoinv.py` | `discoinv.py` |
| `parse_file` | `discoinv.py` | `discoinv.py` |
| `stage_inventory` | `discoinv.py` | `discoinv.py` |
| `Index` | `discograph.py` | `discograph.py` |
| `type_name` | `discograph.py` | `discograph.py` |
| `stage_graph` | `discograph.py` | `discograph.py` |
| `DATA_BASES` | `discoroles.py` | `discoroles.py` |
| `data_classes` | `discoroles.py` | `discoroles.py` |
| `role_of` | `discoroles.py` | `discoroles.py` |
| `stage_roles` | `discoroles.py` | `discoroles.py` |
| `stage_groups` | `discogroups.py` | `discogroups.py` |
| `scc` | `discoasis.py` | `discoasis.py` |
| `stage_asis` | `discoasis.py` | `discoasis.py` |
| `ALIASES` | `discomap.py` | `discomap.py` |
| `ROLE_PLACE` | `discomap.py` | `discomap.py` |
| `NO_DOMAIN` | `discomap.py` | `discomap.py` |
| `build_map` | `discomap.py` | `discomap.py` |
| `_test_command` | `discomap.py` | `discomap.py` |
| `stage_mapping` | `discomap.py` | `discomap.py` |
| `layout_check` | `discomap.py` | `discomap.py` |
| `write_flows` | `discomap.py` | `discomap.py` |
| `route_flow` | `discoreport.py` | `discoreport.py` |
| `stage_report` | `discoreport.py` | `discoreport.py` |
| `STAGES` | `discocli.py` | `discocli.py` |
| `run` | `discocli.py` | `discocli.py` |
| `status` | `discocli.py` | `discocli.py` |
| `stale_after_answers` | `discocli.py` | `discocli.py` |
| `main` | `discocli.py` | `discocli.py` |

### `guard_bash.py`

Tür: üst cephe. Satır: 123.
Gövde: `gbdecide.py`, `gbdeploy.py`, `gbenv.py`, `gbrun.py`, `gbsecret.py`, `gbseg.py`, `gbsplit.py`, `gbtest.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `split_segments` | `gbsplit.py` | `gbsplit.py` |
| `project_commands` | `gbsplit.py` | `gbsplit.py` |
| `WRAPPERS` | `gbsplit.py` | `gbsplit.py` |
| `WRAPPER_VALUE` | `gbsplit.py` | `gbsplit.py` |
| `SHELLS` | `gbsplit.py` | `gbsplit.py` |
| `STATE` | `gbsplit.py` | `gbsplit.py` |
| `STATE_PATHS` | `gbsplit.py` | `gbsplit.py` |
| `state_hit` | `gbsplit.py` | `gbsplit.py` |
| `GIT_PLAIN` | `gbsplit.py` | `gbsplit.py` |
| `known_heads` | `gbsplit.py` | `gbsplit.py` |
| `unwrap` | `gbsplit.py` | `gbsplit.py` |
| `subcommand` | `gbsplit.py` | `gbsplit.py` |
| `is_secret` | `gbsecret.py` | `gbsecret.py` |
| `env_token` | `gbsecret.py` | `gbsecret.py` |
| `braces` | `gbsecret.py` | `gbsecret.py` |
| `env_name` | `gbsecret.py` | `gbsecret.py` |
| `ENV_NAMES` | `gbsecret.py` | `gbsecret.py` |
| `CODE_EXT` | `gbsecret.py` | `gbsecret.py` |
| `_values` | `gbsecret.py` | `gbsecret.py` |
| `_candidates` | `gbsecret.py` | `gbsecret.py` |
| `_excludes_all_env` | `gbsecret.py` | `gbsecret.py` |
| `GREP_VALUE` | `gbsecret.py` | `gbsecret.py` |
| `_grep_paths` | `gbsecret.py` | `gbsecret.py` |
| `SAFE_GREP_SHORT` | `gbsecret.py` | `gbsecret.py` |
| `SAFE_GREP_LONG` | `gbsecret.py` | `gbsecret.py` |
| `_safe_grep_short` | `gbsecret.py` | `gbsecret.py` |
| `RG_VALUE` | `gbsecret.py` | `gbsecret.py` |
| `rg_globs` | `gbsecret.py` | `gbsecret.py` |
| `recursive_env_leak` | `gbenv.py` | `gbenv.py` |
| `exclusion_values` | `gbenv.py` | `gbenv.py` |
| `unquoted_paren` | `gbenv.py` | `gbenv.py` |
| `SHELL_FLAGS` | `gbenv.py` | `gbenv.py` |
| `shell_text` | `gbenv.py` | `gbenv.py` |
| `env_guard` | `gbenv.py` | `gbenv.py` |
| `is_nightshift_env` | `gbenv.py` | `gbenv.py` |
| `check_git_write` | `gbenv.py` | `gbenv.py` |
| `check_compose` | `gbenv.py` | `gbenv.py` |
| `WT` | `gbdeploy.py` | `gbdeploy.py` |
| `GLOB` | `gbdeploy.py` | `gbdeploy.py` |
| `Ctx` | `gbdeploy.py` | `gbdeploy.py` |
| `_paths` | `gbdeploy.py` | `gbdeploy.py` |
| `check_git_deployer` | `gbdeploy.py` | `gbdeploy.py` |
| `is_seed` | `gbdeploy.py` | `gbdeploy.py` |
| `check_mkdir_deployer` | `gbdeploy.py` | `gbdeploy.py` |
| `deploy_kind` | `gbdeploy.py` | `gbdeploy.py` |
| `check_nightshift_path` | `gbdeploy.py` | `gbdeploy.py` |
| `_prefix_of` | `gbdeploy.py` | `gbdeploy.py` |
| `check_report` | `gbdeploy.py` | `gbdeploy.py` |
| `without_work` | `gbdeploy.py` | `gbdeploy.py` |
| `baseline_read_only` | `gbdeploy.py` | `gbdeploy.py` |
| `check_deployer` | `gbdeploy.py` | `gbdeploy.py` |
| `INLINE` | `gbrun.py` | `gbrun.py` |
| `INLINE_LONG` | `gbrun.py` | `gbrun.py` |
| `CODE_MODULES` | `gbrun.py` | `gbrun.py` |
| `INFO_FLAGS` | `gbrun.py` | `gbrun.py` |
| `RUNNERS` | `gbrun.py` | `gbrun.py` |
| `RUNNER_VALUE` | `gbrun.py` | `gbrun.py` |
| `AWKS` | `gbrun.py` | `gbrun.py` |
| `GIT_C_SAFE` | `gbrun.py` | `gbrun.py` |
| `EXEC_ENV` | `gbrun.py` | `gbrun.py` |
| `_interp_key` | `gbrun.py` | `gbrun.py` |
| `command_heads` | `gbrun.py` | `gbrun.py` |
| `inline_code` | `gbrun.py` | `gbrun.py` |
| `LOCAL_REF` | `gbrun.py` | `gbrun.py` |
| `_CWD` | `gbrun.py` | `gbrun.py` |
| `_ref_like` | `gbrun.py` | `gbrun.py` |
| `_foreign` | `gbrun.py` | `gbrun.py` |
| `RESET_MODES` | `gbrun.py` | `gbrun.py` |
| `foreign_ref` | `gbrun.py` | `gbrun.py` |
| `check_writer_git` | `gbrun.py` | `gbrun.py` |
| `check_segment` | `gbseg.py` | `gbseg.py` |
| `OLD_SLUG` | `gbdecide.py` | `gbdecide.py` |
| `nightshift_repo_slug` | `gbdecide.py` | `gbdecide.py` |
| `check_main` | `gbdecide.py` | `gbdecide.py` |
| `decide` | `gbdecide.py` | `gbdecide.py` |
| `HINT` | `gbdecide.py` | `gbdecide.py` |
| `hint_for` | `gbdecide.py` | `gbdecide.py` |
| `self_test` | `gbtest.py` | `gbtest.py` |

### `layout.py`

Tür: üst cephe. Satır: 736.
Yükleyen: `bin/nightshift`.
Gövde: `apps.py`, `archaudit.py`, `archfacts.py`, `archmap.py`, `check.py`, `cli.py`, `data.py`, `datamodel.py`, `decisions.py`, `deploy.py`, `deploymap.py`, `libmap.py`, `libtree.py`, `migrate.py`, `mutate.py`, `openapi.py`, `reqs.py`, `requirements.py`, `resources.py`, `rules.py`, `scinit.py`, `scown.py`, `sctpl.py`, `system.py`, `uimap.py`, `vcode.py`, `vgate.py`, `vsurf.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `satisfies_map` | `reqs.py` | `reqs.py` |
| `fr_errors` | `reqs.py` | `reqs.py` |
| `requirement_problems` | `reqs.py` | `reqs.py` |
| `meaning_warnings` | `reqs.py` | `reqs.py` |
| `evidence` | `reqs.py` | `reqs.py` |
| `evidence_lines` | `reqs.py` | `reqs.py` |
| `reqs_summary` | `reqs.py` | `reqs.py` |
| `mutants` | `mutate.py` | `mutate.py` |
| `changed_lines` | `mutate.py` | `mutate.py` |
| `restore_mutation` | `mutate.py` | `mutate.py` |
| `mutate` | `mutate.py` | `mutate.py` |
| `mutate_lines` | `mutate.py` | `mutate.py` |
| `deploy_source` | `data.py` | `data.py` |
| `resource_file` | `data.py` | `data.py` |
| `read_resources` | `data.py` | `data.py` |
| `resource_inputs` | `data.py` | `data.py` |
| `resource_warnings` | `data.py` | `data.py` |
| `runtime_processes` | `data.py` | `data.py` |
| `system_map_violations` | `data.py` | `data.py` |
| `system_map` | `data.py` | `data.py` |
| `infra_brief` | `data.py` | `data.py` |
| `plan_brief` | `data.py` | `data.py` |
| `data_gaps` | `data.py` | `data.py` |
| `draft_data` | `data.py` | `data.py` |
| `edit_list` | `data.py` | `data.py` |
| `resource_add` | `data.py` | `data.py` |
| `decision_problems` | `data.py` | `data.py` |
| `phase_due` | `data.py` | `data.py` |
| `code_models` | `data.py` | `data.py` |
| `migration_gap` | `data.py` | `data.py` |
| `alembic_check_missing` | `data.py` | `data.py` |
| `data_problems` | `data.py` | `data.py` |
| `data_diff` | `data.py` | `data.py` |
| `compose_services` | `data.py` | `data.py` |
| `migrate` | `migrate.py` | `migrate.py` |
| `surface_move` | `migrate.py` | `migrate.py` |
| `owns_move` | `migrate.py` | `migrate.py` |
| `apply_writes` | `migrate.py` | `migrate.py` |
| `migration_move` | `migrate.py` | `migrate.py` |
| `ini_get` | `migrate.py` | `migrate.py` |
| `ini_set` | `migrate.py` | `migrate.py` |
| `name_violations` | `rules.py` | `rules.py` |
| `placement_violations` | `rules.py` | `rules.py` |
| `exact_exists` | `rules.py` | `rules.py` |
| `py_imports` | `rules.py` | `rules.py` |
| `ts_imports` | `rules.py` | `rules.py` |
| `excepted` | `rules.py` | `rules.py` |
| `import_violations` | `rules.py` | `rules.py` |
| `migration_root` | `rules.py` | `rules.py` |
| `alembic_ini` | `rules.py` | `rules.py` |
| `walk_own` | `rules.py` | `rules.py` |
| `app_home` | `rules.py` | `rules.py` |
| `alembic_ini_text` | `rules.py` | `rules.py` |
| `inner_migration_dirs` | `rules.py` | `rules.py` |
| `outside_migrations` | `rules.py` | `rules.py` |
| `tenancy` | `rules.py` | `rules.py` |
| `migration_warnings` | `rules.py` | `rules.py` |
| `core_warnings` | `rules.py` | `rules.py` |
| `except_violations` | `rules.py` | `rules.py` |
| `except_warnings` | `rules.py` | `rules.py` |
| `password_violations` | `rules.py` | `rules.py` |
| `sql_concat_violations` | `rules.py` | `rules.py` |
| `sensitive_lib_contract_errors` | `rules.py` | `rules.py` |
| `api_schema_violations` | `rules.py` | `rules.py` |
| `git_toplevel` | `rules.py` | `rules.py` |
| `contract_rules` | `rules.py` | `rules.py` |
| `contract_binding_problems` | `rules.py` | `rules.py` |
| `production_gate_warnings` | `rules.py` | `rules.py` |
| `debug_gate_warnings` | `rules.py` | `rules.py` |
| `process_secret_warnings` | `rules.py` | `rules.py` |
| `client_roles` | `rules.py` | `rules.py` |
| `is_client` | `rules.py` | `rules.py` |
| `client_warnings` | `rules.py` | `rules.py` |
| `engine_warnings` | `rules.py` | `rules.py` |
| `code_only` | `rules.py` | `rules.py` |
| `content_violations` | `rules.py` | `rules.py` |
| `contract_violations` | `rules.py` | `rules.py` |
| `lib_violations` | `rules.py` | `rules.py` |
| `package_violations` | `rules.py` | `rules.py` |
| `docstring_violations` | `rules.py` | `rules.py` |
| `ts_docstring_violations` | `rules.py` | `rules.py` |
| `norm` | `check.py` | `check.py` |
| `raw_check` | `check.py` | `check.py` |
| `test_tree_warnings` | `check.py` | `check.py` |
| `main_checkout` | `check.py` | `check.py` |
| `work_worktree` | `check.py` | `check.py` |
| `main_tests_run` | `check.py` | `check.py` |
| `main_baseline` | `check.py` | `check.py` |
| `baseline` | `check.py` | `check.py` |
| `baseline_list` | `check.py` | `check.py` |
| `path_problems` | `check.py` | `check.py` |
| `templates` | `sctpl.py` | `sctpl.py` |
| `unplanned_text` | `scown.py` | `scown.py` |
| `unplan` | `scown.py` | `scown.py` |
| `register` | `scown.py` | `scown.py` |
| `ownership_home` | `scown.py` | `scown.py` |
| `ownership_draft` | `scown.py` | `scown.py` |
| `declared_apps` | `scown.py` | `scown.py` |
| `local_app_dir` | `scown.py` | `scown.py` |
| `app_scopes` | `scown.py` | `scown.py` |
| `fill_gates` | `scown.py` | `scown.py` |
| `write_ownership` | `scown.py` | `scown.py` |
| `ensure_ownership` | `scown.py` | `scown.py` |
| `surface_home` | `scown.py` | `scown.py` |
| `test_command` | `scinit.py` | `scinit.py` |
| `check_test_command` | `scinit.py` | `scinit.py` |
| `scaffold` | `scinit.py` | `scinit.py` |
| `init` | `scinit.py` | `scinit.py` |
| `app_standard` | `apps.py` | `apps.py` |
| `mapped_apps` | `apps.py` | `apps.py` |
| `plan_root` | `apps.py` | `apps.py` |
| `product_check` | `apps.py` | `apps.py` |
| `plan_choice` | `apps.py` | `apps.py` |
| `plan_choice_problem` | `apps.py` | `apps.py` |
| `app_roots` | `apps.py` | `apps.py` |
| `resolve_app` | `apps.py` | `apps.py` |
| `app_folder` | `apps.py` | `apps.py` |
| `repo_path` | `apps.py` | `apps.py` |
| `existing_code` | `apps.py` | `apps.py` |
| `arch_skeleton` | `apps.py` | `apps.py` |
| `discover` | `apps.py` | `apps.py` |
| `_flow_problems_at` | `vgate.py` | `vgate.py` |
| `gate_defer` | `vgate.py` | `vgate.py` |
| `defer_owner` | `vgate.py` | `vgate.py` |
| `deferred_flow` | `vgate.py` | `vgate.py` |
| `was_before` | `vgate.py` | `vgate.py` |
| `job_gate` | `vgate.py` | `vgate.py` |
| `surface_breaks` | `vsurf.py` | `vsurf.py` |
| `untested_surface` | `vsurf.py` | `vsurf.py` |
| `ui_gate` | `vsurf.py` | `vsurf.py` |
| `ui_command` | `vsurf.py` | `vsurf.py` |
| `code_command` | `vcode.py` | `vcode.py` |
| `env_hint` | `vcode.py` | `vcode.py` |
| `sync_flow` | `vcode.py` | `vcode.py` |
| `flow_diff` | `vcode.py` | `vcode.py` |
| `deploy_report` | `deploy.py` | `deploy.py` |
| `deploy_init` | `deploy.py` | `deploy.py` |
| `deploy_detect` | `deploy.py` | `deploy.py` |
| `scenario_notes` | `deploy.py` | `deploy.py` |
| `feature_view` | `cli.py` | `cli.py` |

### `libmap.py`

Tür: üst cephe. Satır: 103.
Yükleyen: `layout.py`.
Gövde: `lmeng.py`, `lmlayer.py`, `lmport.py`, `lmpure.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `packages` | `lmpure.py` | `lmpure.py` |
| `_mods` | `lmpure.py` | `lmpure.py` |
| `_match` | `lmpure.py` | `lmpure.py` |
| `_excepted` | `lmpure.py` | `lmpure.py` |
| `rules` | `lmpure.py` | `lmpure.py` |
| `stages` | `lmpure.py` | `lmpure.py` |
| `helpers` | `lmpure.py` | `lmpure.py` |
| `_guarded` | `lmpure.py` | `lmpure.py` |
| `_qualnames` | `lmpure.py` | `lmpure.py` |
| `_chain` | `lmpure.py` | `lmpure.py` |
| `impurities` | `lmpure.py` | `lmpure.py` |
| `_stdlib` | `lmpure.py` | `lmpure.py` |
| `allowed_external` | `lmpure.py` | `lmpure.py` |
| `foreign` | `lmpure.py` | `lmpure.py` |
| `purity` | `lmpure.py` | `lmpure.py` |
| `_reached` | `lmlayer.py` | `lmlayer.py` |
| `layering` | `lmlayer.py` | `lmlayer.py` |
| `_children_key` | `lmlayer.py` | `lmlayer.py` |
| `graph` | `lmlayer.py` | `lmlayer.py` |
| `cycles` | `lmlayer.py` | `lmlayer.py` |
| `levels` | `lmlayer.py` | `lmlayer.py` |
| `crossings` | `lmlayer.py` | `lmlayer.py` |
| `_is_protocol` | `lmport.py` | `lmport.py` |
| `_meths` | `lmport.py` | `lmport.py` |
| `ports` | `lmport.py` | `lmport.py` |
| `outside_names` | `lmport.py` | `lmport.py` |
| `surface` | `lmport.py` | `lmport.py` |
| `stage_map` | `lmport.py` | `lmport.py` |
| `kind` | `lmport.py` | `lmport.py` |
| `_engine_mod` | `lmeng.py` | `lmeng.py` |
| `_is_list_ann` | `lmeng.py` | `lmeng.py` |
| `_is_bool_ann` | `lmeng.py` | `lmeng.py` |
| `_fields` | `lmeng.py` | `lmeng.py` |
| `_pkg_class` | `lmeng.py` | `lmeng.py` |
| `_return_names` | `lmeng.py` | `lmeng.py` |
| `_self_store` | `lmeng.py` | `lmeng.py` |
| `_handler_names` | `lmeng.py` | `lmeng.py` |
| `_has_raise` | `lmeng.py` | `lmeng.py` |
| `state_assigns` | `lmeng.py` | `lmeng.py` |
| `degraded_gaps` | `lmeng.py` | `lmeng.py` |
| `port_swallows` | `lmeng.py` | `lmeng.py` |

### `plan.py`

Tür: üst cephe. Satır: 91.
Yükleyen: `bin/nightshift`.
Gövde: `planbacklog.py`, `planboard.py`, `plancard.py`, `plancheck.py`, `plancli.py`, `plangaps.py`, `plangate.py`, `planscope.py`, `planstore.py`, `plansuite.py`, `plansurface.py`, `plantask.py`, `plantouch.py`, `planview.py`, `planwrite.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `word` | `planwrite.py` | `planwrite.py` |
| `emit` | `planwrite.py` | `planwrite.py` |
| `REVIEWS` | `planwrite.py` | `planwrite.py` |
| `STOPS` | `planwrite.py` | `planwrite.py` |
| `render_index` | `planwrite.py` | `planwrite.py` |
| `render_phase` | `planwrite.py` | `planwrite.py` |
| `write_atomic` | `planwrite.py` | `planwrite.py` |
| `approval` | `planwrite.py` | `planwrite.py` |
| `phase_no` | `planwrite.py` | `planwrite.py` |
| `flow_id` | `planwrite.py` | `planwrite.py` |
| `done_of` | `planwrite.py` | `planwrite.py` |
| `package_defs` | `plansurface.py` | `plansurface.py` |
| `defines` | `plansurface.py` | `plansurface.py` |
| `call_names` | `plansurface.py` | `plansurface.py` |
| `KIND_SURFACE` | `plansurface.py` | `plansurface.py` |
| `HTTP_METHODS` | `plansurface.py` | `plansurface.py` |
| `flow_surface` | `plansurface.py` | `plansurface.py` |
| `entry_packages` | `plansurface.py` | `plansurface.py` |
| `PlanStore` | `planstore.py` | `planstore.py` |
| `PlanTouch` | `plantouch.py` | `plantouch.py` |
| `PlanTask` | `plantask.py` | `plantask.py` |
| `PlanScope` | `planscope.py` | `planscope.py` |
| `PlanGaps` | `plangaps.py` | `plangaps.py` |
| `PlanBoard` | `planboard.py` | `planboard.py` |
| `PlanView` | `planview.py` | `planview.py` |
| `PlanCard` | `plancard.py` | `plancard.py` |
| `PlanCheck` | `plancheck.py` | `plancheck.py` |
| `parser` | `plancli.py` | `plancli.py` |
| `main` | `plancli.py` | `plancli.py` |
| `cmd_triage` | `plancli.py` | `plancli.py` |
| `SKIP_LINES` | `plansuite.py` | `plansuite.py` |
| `skipped_tests` | `plansuite.py` | `plansuite.py` |
| `exit_command` | `plansuite.py` | `plansuite.py` |
| `GATE_MISSING` | `plansuite.py` | `plansuite.py` |
| `ENV_EXEMPT` | `plansuite.py` | `plansuite.py` |
| `GATE_FIX_HINT` | `plansuite.py` | `plansuite.py` |
| `gate_missing` | `plansuite.py` | `plansuite.py` |
| `lock_missing` | `plansuite.py` | `plansuite.py` |
| `gate_step` | `plansuite.py` | `plansuite.py` |
| `env_down` | `plansuite.py` | `plansuite.py` |
| `run_suite` | `plansuite.py` | `plansuite.py` |
| `check_env` | `plansuite.py` | `plansuite.py` |
| `phase_docs` | `plansuite.py` | `plansuite.py` |
| `mutation_lines` | `plangate.py` | `plangate.py` |
| `exit_tests` | `plangate.py` | `plangate.py` |
| `GATE_FIX` | `plangate.py` | `plangate.py` |
| `gap_text` | `plangate.py` | `plangate.py` |
| `flow_gaps` | `plangate.py` | `plangate.py` |
| `tier_gates` | `plangate.py` | `plangate.py` |
| `phase_mutation` | `plangate.py` | `plangate.py` |
| `close_gate` | `plangate.py` | `plangate.py` |
| `_mark_phases` | `plangate.py` | `plangate.py` |
| `cmd_advance` | `plangate.py` | `plangate.py` |
| `cmd_assume` | `plangate.py` | `plangate.py` |
| `cmd_init` | `plangate.py` | `plangate.py` |
| `SEVERITY` | `planbacklog.py` | `planbacklog.py` |
| `GATED` | `planbacklog.py` | `planbacklog.py` |
| `BACKLOG_HEAD` | `planbacklog.py` | `planbacklog.py` |
| `next_backlog_id` | `planbacklog.py` | `planbacklog.py` |
| `backlog_items` | `planbacklog.py` | `planbacklog.py` |
| `backlog_save` | `planbacklog.py` | `planbacklog.py` |
| `plan_lost` | `planbacklog.py` | `planbacklog.py` |
| `heavier` | `planbacklog.py` | `planbacklog.py` |
| `backlog_add` | `planbacklog.py` | `planbacklog.py` |
| `backlog_due` | `planbacklog.py` | `planbacklog.py` |
| `backlog_line` | `planbacklog.py` | `planbacklog.py` |
| `current_phases` | `planbacklog.py` | `planbacklog.py` |
| `backlog_gate` | `planbacklog.py` | `planbacklog.py` |
| `flag_target` | `planbacklog.py` | `planbacklog.py` |

### `rules.py`

Tür: iç içe cephe. Satır: 210.
Yükleyen: `layout.py`.
Gövde: `client.py`, `content.py`, `contracts.py`, `imports.py`, `migrations.py`, `placement.py`, `surface.py`.

### `bin/nightshift`

Komut cephesi. Gövde: `layout.py`, `nsarchive.py`, `nscli.py`, `nsclose.py`, `nsdecide.py`, `nsdigest.py`, `nsengine.py`, `nsgate.py`, `nslife.py`, `nsnext.py`, `nsopen.py`, `nsplan.py`, `nsproject.py`, `nsrisk.py`, `nsyaml.py`, `plan.py`.

| Ad | Tanım | Alındığı dosya |
|---|---|---|
| `_KV` | `nsyaml.py` | `nsyaml.py` |
| `_strip_comment` | `nsyaml.py` | `nsyaml.py` |
| `_split_flow` | `nsyaml.py` | `nsyaml.py` |
| `_scalar` | `nsyaml.py` | `nsyaml.py` |
| `_entries` | `nsyaml.py` | `nsyaml.py` |
| `_block` | `nsyaml.py` | `nsyaml.py` |
| `_seq` | `nsyaml.py` | `nsyaml.py` |
| `_map` | `nsyaml.py` | `nsyaml.py` |
| `parse_yaml` | `nsyaml.py` | `nsyaml.py` |
| `_PLAIN` | `nsyaml.py` | `nsyaml.py` |
| `_emit_scalar` | `nsyaml.py` | `nsyaml.py` |
| `dump_yaml` | `nsyaml.py` | `nsyaml.py` |
| `git` | `nsproject.py` | `nsproject.py` |
| `link_dependencies` | `nsproject.py` | `nsproject.py` |
| `job_root` | `nsproject.py` | `nsproject.py` |
| `find_root` | `nsproject.py` | `nsproject.py` |
| `APP_TEST` | `nsproject.py` | `nsproject.py` |
| `read_manifest` | `nsproject.py` | `nsproject.py` |
| `tests_root` | `nsproject.py` | `nsproject.py` |
| `gate_line` | `nsproject.py` | `nsproject.py` |
| `require_test` | `nsproject.py` | `nsproject.py` |
| `in_app` | `nsproject.py` | `nsproject.py` |
| `app_of` | `nsproject.py` | `nsproject.py` |
| `app_test_command` | `nsproject.py` | `nsproject.py` |
| `Project` | `nsproject.py` | `nsproject.py` |
| `stamp` | `nsproject.py` | `nsproject.py` |
| `parse_stamp` | `nsproject.py` | `nsproject.py` |
| `who_default` | `nsproject.py` | `nsproject.py` |
| `paths_overlap` | `nsproject.py` | `nsproject.py` |
| `in_scope` | `nsproject.py` | `nsproject.py` |
| `open_record` | `nsproject.py` | `nsproject.py` |
| `glob_match` | `nsproject.py` | `nsproject.py` |
| `clean_file` | `nsproject.py` | `nsproject.py` |
| `slugify` | `nsproject.py` | `nsproject.py` |
| `head_and_dirty` | `nsproject.py` | `nsproject.py` |
| `out_of_scope` | `nsproject.py` | `nsproject.py` |
| `requires_for` | `nsproject.py` | `nsproject.py` |
| `latest_report` | `nsproject.py` | `nsproject.py` |
| `active_overlap` | `nsproject.py` | `nsproject.py` |
| `create_lock` | `nsproject.py` | `nsproject.py` |
| `strictest` | `nsrisk.py` | `nsrisk.py` |
| `app_prefix` | `nsrisk.py` | `nsrisk.py` |
| `is_flow_contract` | `nsrisk.py` | `nsrisk.py` |
| `class_paths` | `nsrisk.py` | `nsrisk.py` |
| `file_risk` | `nsrisk.py` | `nsrisk.py` |
| `path_areas` | `nsrisk.py` | `nsrisk.py` |
| `task_area` | `nsrisk.py` | `nsrisk.py` |
| `task_risk` | `nsrisk.py` | `nsrisk.py` |
| `missing_path_problems` | `nsrisk.py` | `nsrisk.py` |
| `reviewer_model` | `nsrisk.py` | `nsrisk.py` |
| `cmd_open` | `nsopen.py` | `nsopen.py` |
| `cmd_claim` | `nsopen.py` | `nsopen.py` |
| `relink` | `nsopen.py` | `nsopen.py` |
| `widen` | `nsopen.py` | `nsopen.py` |
| `rescope_from_ownership` | `nsopen.py` | `nsopen.py` |
| `cmd_rescope` | `nsopen.py` | `nsopen.py` |
| `rescope` | `nsopen.py` | `nsopen.py` |
| `cmd_beat` | `nslife.py` | `nslife.py` |
| `needless_round` | `nslife.py` | `nslife.py` |
| `cmd_round` | `nslife.py` | `nslife.py` |
| `cmd_block` | `nslife.py` | `nslife.py` |
| `cmd_report` | `nslife.py` | `nslife.py` |
| `cmd_approve` | `nslife.py` | `nslife.py` |
| `cmd_reject` | `nslife.py` | `nslife.py` |
| `plan_approval` | `nslife.py` | `nslife.py` |
| `contract_changes` | `nsclose.py` | `nsclose.py` |
| `docs_to_review` | `nsclose.py` | `nsclose.py` |
| `close_problems` | `nsclose.py` | `nsclose.py` |
| `cmd_close` | `nsclose.py` | `nsclose.py` |
| `migration_note` | `nsclose.py` | `nsclose.py` |
| `DERIVED` | `nsclose.py` | `nsclose.py` |
| `refresh_derived` | `nsclose.py` | `nsclose.py` |
| `root_branch` | `nsclose.py` | `nsclose.py` |
| `merge_state` | `nsclose.py` | `nsclose.py` |
| `unmerged_failures` | `nsclose.py` | `nsclose.py` |
| `merge_into_root` | `nsclose.py` | `nsclose.py` |
| `cmd_cancel` | `nsclose.py` | `nsclose.py` |
| `drop_stale` | `nsdecide.py` | `nsdecide.py` |
| `read_decisions` | `nsdecide.py` | `nsdecide.py` |
| `decision_applies` | `nsdecide.py` | `nsdecide.py` |
| `read_decisions_file` | `nsdecide.py` | `nsdecide.py` |
| `related_decisions` | `nsdecide.py` | `nsdecide.py` |
| `job_apps` | `nsdecide.py` | `nsdecide.py` |
| `show_for` | `nsdecide.py` | `nsdecide.py` |
| `cmd_decisions` | `nsdecide.py` | `nsdecide.py` |
| `cmd_show` | `nsdecide.py` | `nsdecide.py` |
| `cmd_status` | `nsdecide.py` | `nsdecide.py` |
| `run_limited` | `nsgate.py` | `nsgate.py` |
| `record_gate` | `nsgate.py` | `nsgate.py` |
| `cmd_gate` | `nsgate.py` | `nsgate.py` |
| `cmd_scope` | `nsgate.py` | `nsgate.py` |
| `areas_of` | `nsgate.py` | `nsgate.py` |
| `cmd_unowned` | `nsgate.py` | `nsgate.py` |
| `cmd_area` | `nsgate.py` | `nsgate.py` |
| `cmd_layout` | `nsengine.py` | `nsengine.py` |
| `cmd_discover` | `nsengine.py` | `nsengine.py` |
| `cmd_env` | `nsengine.py` | `nsengine.py` |
| `cmd_issue` | `nsengine.py` | `nsengine.py` |
| `cmd_shape` | `nsengine.py` | `nsengine.py` |
| `arch_root` | `nsplan.py` | `nsplan.py` |
| `the_plan` | `nsplan.py` | `nsplan.py` |
| `plan_sync` | `nsplan.py` | `nsplan.py` |
| `plan_task` | `nsplan.py` | `nsplan.py` |
| `plan_deferred` | `nsplan.py` | `nsplan.py` |
| `wt_of` | `nsplan.py` | `nsplan.py` |
| `own_base` | `nsplan.py` | `nsplan.py` |
| `from_merged` | `nsplan.py` | `nsplan.py` |
| `registry_problems` | `nsplan.py` | `nsplan.py` |
| `merge_branches` | `nsplan.py` | `nsplan.py` |
| `dependency_branches` | `nsplan.py` | `nsplan.py` |
| `resume_dependency` | `nsplan.py` | `nsplan.py` |
| `cmd_plan` | `nsnext.py` | `nsnext.py` |
| `cmd_next` | `nsnext.py` | `nsnext.py` |
| `cmd_take` | `nsnext.py` | `nsnext.py` |
| `flows_dir` | `nsnext.py` | `nsnext.py` |
| `uncommitted` | `nsnext.py` | `nsnext.py` |
| `cmd_flag` | `nsnext.py` | `nsnext.py` |
| `need_of` | `nsnext.py` | `nsnext.py` |
| `task_need` | `nsnext.py` | `nsnext.py` |
| `flag_need` | `nsnext.py` | `nsnext.py` |
| `_event_item` | `nsnext.py` | `nsnext.py` |
| `merged_elsewhere` | `nsnext.py` | `nsnext.py` |
| `cmd_digest` | `nsdigest.py` | `nsdigest.py` |
| `card_ask` | `nsarchive.py` | `nsarchive.py` |
| `work_summary` | `nsarchive.py` | `nsarchive.py` |
| `phase_summary` | `nsarchive.py` | `nsarchive.py` |
| `closing_section` | `nsarchive.py` | `nsarchive.py` |
| `archive_phases` | `nsarchive.py` | `nsarchive.py` |
| `manual_merges` | `nsarchive.py` | `nsarchive.py` |
| `loose_branches` | `nsarchive.py` | `nsarchive.py` |
| `cmd_archive` | `nsarchive.py` | `nsarchive.py` |
| `build_parser` | `nscli.py` | `nscli.py` |
| `main` | `nscli.py` | `nscli.py` |

## Ad dizini

Cepheye alınan her ad. Tanım sütunu gövde dosyasıdır; iç içe cephe adı çocuktan almışsa tanım çocuktadır.

| Ad | Tanım | Cephe |
|---|---|---|
| `ALIASES` | `discomap.py` | `discover.py` |
| `APP_TEST` | `nsproject.py` | `bin/nightshift` |
| `ASSERTED` | `testrun.py` | `archmap.py` |
| `AWKS` | `gbrun.py` | `guard_bash.py` |
| `BACKLOG_HEAD` | `planbacklog.py` | `plan.py` |
| `BROKEN` | `testrun.py` | `archmap.py` |
| `CAP` | `lookup.py` | `archmap.py` |
| `CARD_LAYERS` | `afcard.py` | `archfacts.py` |
| `CLAIM_CALLS` | `claims.py` | `archmap.py` |
| `CODE_EXT` | `gbsecret.py` | `guard_bash.py` |
| `CODE_MODULES` | `gbrun.py` | `guard_bash.py` |
| `CONDITIONAL_SKIPS` | `claims.py` | `archmap.py` |
| `Ctx` | `gbdeploy.py` | `guard_bash.py` |
| `DATA_BASES` | `discoroles.py` | `discover.py` |
| `DECISIONS` | `discodec.py` | `discover.py` |
| `DERIVED` | `nsclose.py` | `bin/nightshift` |
| `DESCRIBE` | `afreview.py` | `archfacts.py` |
| `DecisionsError` | `discodec.py` | `discover.py` |
| `ENDPOINT` | `testrun.py` | `archmap.py` |
| `ENV_DOWN` | `testrun.py` | `archmap.py` |
| `ENV_EXEMPT` | `plansuite.py` | `plan.py` |
| `ENV_NAMES` | `gbsecret.py` | `guard_bash.py` |
| `EVIDENCE` | `afauth.py` | `archfacts.py` |
| `EXEC_ENV` | `gbrun.py` | `guard_bash.py` |
| `FLOW_CAP` | `anchor.py` | `archmap.py` |
| `FLOW_PARTS` | `flowview.py` | `archmap.py` |
| `FLOW_STATES` | `afreview.py` | `archfacts.py` |
| `GATED` | `planbacklog.py` | `plan.py` |
| `GATE_FIX` | `plangate.py` | `plan.py` |
| `GATE_FIX_HINT` | `plansuite.py` | `plan.py` |
| `GATE_MISSING` | `plansuite.py` | `plan.py` |
| `GIT_C_SAFE` | `gbrun.py` | `guard_bash.py` |
| `GIT_PLAIN` | `gbsplit.py` | `guard_bash.py` |
| `GLOB` | `gbdeploy.py` | `guard_bash.py` |
| `GREP_VALUE` | `gbsecret.py` | `guard_bash.py` |
| `HASH_SKIP` | `afreview.py` | `archfacts.py` |
| `HINT` | `gbdecide.py` | `guard_bash.py` |
| `HTTP_METHODS` | `plansurface.py` | `plan.py` |
| `HUMAN` | `afcard.py` | `archfacts.py` |
| `IMPORT_AS` | `afcard.py` | `archfacts.py` |
| `INFO_FLAGS` | `gbrun.py` | `guard_bash.py` |
| `INLINE` | `gbrun.py` | `guard_bash.py` |
| `INLINE_LONG` | `gbrun.py` | `guard_bash.py` |
| `Index` | `discograph.py` | `discover.py` |
| `JSTR` | `discodec.py` | `discover.py` |
| `KIND_SURFACE` | `plansurface.py` | `plan.py` |
| `KNOWN_PORTS` | `testrun.py` | `archmap.py` |
| `LINE_BREAKS` | `afreview.py` | `archfacts.py` |
| `LOCAL_REF` | `gbrun.py` | `guard_bash.py` |
| `LOCKS` | `afcard.py` | `archfacts.py` |
| `NO_DOMAIN` | `discomap.py` | `discover.py` |
| `OLD_SLUG` | `gbdecide.py` | `guard_bash.py` |
| `OPS_CAP` | `afcard.py` | `archfacts.py` |
| `ORDER` | `impact.py` | `archmap.py` |
| `Outline` | `stout.py` | `archmap.py` |
| `PKG_DIR` | `afcard.py` | `archfacts.py` |
| `PlanBoard` | `planboard.py` | `plan.py` |
| `PlanCard` | `plancard.py` | `plan.py` |
| `PlanCheck` | `plancheck.py` | `plan.py` |
| `PlanGaps` | `plangaps.py` | `plan.py` |
| `PlanScope` | `planscope.py` | `plan.py` |
| `PlanStore` | `planstore.py` | `plan.py` |
| `PlanTask` | `plantask.py` | `plan.py` |
| `PlanTouch` | `plantouch.py` | `plan.py` |
| `PlanView` | `planview.py` | `plan.py` |
| `Project` | `nsproject.py` | `bin/nightshift` |
| `QUEUE` | `afrun.py` | `archfacts.py` |
| `RESET_MODES` | `gbrun.py` | `guard_bash.py` |
| `REVIEWS` | `afreview.py` | `archfacts.py` |
| `REVIEWS` | `planwrite.py` | `plan.py` |
| `RG_VALUE` | `gbsecret.py` | `guard_bash.py` |
| `ROLE_PLACE` | `discomap.py` | `discover.py` |
| `RUNNERS` | `gbrun.py` | `guard_bash.py` |
| `RUNNER_VALUE` | `gbrun.py` | `guard_bash.py` |
| `SAFE_GREP_LONG` | `gbsecret.py` | `guard_bash.py` |
| `SAFE_GREP_SHORT` | `gbsecret.py` | `guard_bash.py` |
| `SECTION` | `testrun.py` | `archmap.py` |
| `SEGMENT` | `flowload.py` | `archmap.py` |
| `SEVERITY` | `planbacklog.py` | `plan.py` |
| `SHELLS` | `gbsplit.py` | `guard_bash.py` |
| `SHELL_FLAGS` | `gbenv.py` | `guard_bash.py` |
| `SKIP_LINES` | `plansuite.py` | `plan.py` |
| `SOURCE_EXT` | `testrun.py` | `archmap.py` |
| `STAGES` | `discocli.py` | `discover.py` |
| `STATE` | `gbsplit.py` | `guard_bash.py` |
| `STATE_PATHS` | `gbsplit.py` | `guard_bash.py` |
| `STOPS` | `planwrite.py` | `plan.py` |
| `Steps` | `stwalk.py` | `archmap.py` |
| `UNBOUND` | `afreview.py` | `archfacts.py` |
| `WAKE` | `afrun.py` | `archfacts.py` |
| `WRAPPERS` | `gbsplit.py` | `guard_bash.py` |
| `WRAPPER_VALUE` | `gbsplit.py` | `guard_bash.py` |
| `WT` | `gbdeploy.py` | `guard_bash.py` |
| `_AF` | `gates.py` | `archmap.py` |
| `_CODE_LINE` | `afwrite.py` | `archfacts.py` |
| `_CONCEPTS` | `afwrite.py` | `archfacts.py` |
| `_CWD` | `gbrun.py` | `guard_bash.py` |
| `_KV` | `nsyaml.py` | `bin/nightshift` |
| `_OLD_ID_END` | `flowmigrate.py` | `archmap.py` |
| `_PLAIN` | `nsyaml.py` | `bin/nightshift` |
| `_TOP_KEY` | `flowmigrate.py` | `archmap.py` |
| `_TYPING_LOWER` | `apischema.py` | `archmap.py` |
| `_abstract` | `afcard.py` | `archfacts.py` |
| `_alias_depends` | `dent.py` | `archmap.py` |
| `_all_test_words` | `dflow.py` | `archmap.py` |
| `_ann_names` | `dmnosql.py` | `datamodel.py` |
| `_ann_type` | `stout.py` | `archmap.py` |
| `_ann_type_raw` | `stout.py` | `archmap.py` |
| `_api` | `lookup.py` | `archmap.py` |
| `_archfacts` | `gates.py` | `archmap.py` |
| `_arrow` | `impact.py` | `archmap.py` |
| `_base` | `afcard.py` | `archfacts.py` |
| `_base_chain` | `dmsql.py` | `datamodel.py` |
| `_behaviour` | `afreview.py` | `archfacts.py` |
| `_behaviour_legacy` | `afreview.py` | `archfacts.py` |
| `_block` | `nsyaml.py` | `bin/nightshift` |
| `_bound` | `afreview.py` | `archfacts.py` |
| `_branch_tests` | `dflow.py` | `archmap.py` |
| `_call_name` | `claims.py` | `archmap.py` |
| `_calls` | `stsync.py` | `archmap.py` |
| `_candidates` | `gbsecret.py` | `guard_bash.py` |
| `_chain` | `stout.py` | `archmap.py` |
| `_chain` | `lmpure.py` | `libmap.py` |
| `_children_key` | `lmlayer.py` | `libmap.py` |
| `_claim_helpers` | `claims.py` | `archmap.py` |
| `_claims` | `claims.py` | `archmap.py` |
| `_class_fields` | `stout.py` | `archmap.py` |
| `_class_lines` | `lookup.py` | `archmap.py` |
| `_class_shape` | `impact.py` | `archmap.py` |
| `_classes` | `dmsql.py` | `datamodel.py` |
| `_code_dump` | `afreview.py` | `archfacts.py` |
| `_code_entries` | `dguess.py` | `archmap.py` |
| `_code_of` | `stout.py` | `archmap.py` |
| `_code_values` | `dguess.py` | `archmap.py` |
| `_concept` | `dflow.py` | `archmap.py` |
| `_concepts_shape` | `afwrite.py` | `archfacts.py` |
| `_const` | `afauth.py` | `archfacts.py` |
| `_const` | `dmsql.py` | `datamodel.py` |
| `_cycle_path` | `graph.py` | `archmap.py` |
| `_dedupe` | `impact.py` | `archmap.py` |
| `_depends_names` | `dent.py` | `archmap.py` |
| `_do_text` | `dflow.py` | `archmap.py` |
| `_doc` | `stwalk.py` | `archmap.py` |
| `_doc_field` | `dmnosql.py` | `datamodel.py` |
| `_doc_lines` | `graph.py` | `archmap.py` |
| `_doc_unwrap` | `dmnosql.py` | `datamodel.py` |
| `_draft_flow` | `dflow.py` | `archmap.py` |
| `_emit_scalar` | `nsyaml.py` | `bin/nightshift` |
| `_engine_mod` | `lmeng.py` | `libmap.py` |
| `_entries` | `nsyaml.py` | `bin/nightshift` |
| `_enum` | `dmnosql.py` | `datamodel.py` |
| `_enums` | `dmsql.py` | `datamodel.py` |
| `_env_line` | `testrun.py` | `archmap.py` |
| `_event_item` | `nsnext.py` | `bin/nightshift` |
| `_excepted` | `lmpure.py` | `libmap.py` |
| `_excludes_all_env` | `gbsecret.py` | `guard_bash.py` |
| `_expr` | `dmsql.py` | `datamodel.py` |
| `_externals` | `afcard.py` | `archfacts.py` |
| `_field` | `dmnosql.py` | `datamodel.py` |
| `_field_call` | `apischema.py` | `archmap.py` |
| `_fields` | `lmeng.py` | `libmap.py` |
| `_flat` | `flowview.py` | `archmap.py` |
| `_flow` | `afcard.py` | `archfacts.py` |
| `_flow_bytes` | `afcard.py` | `archfacts.py` |
| `_flow_calls` | `afcard.py` | `archfacts.py` |
| `_flow_key` | `afcard.py` | `archfacts.py` |
| `_flow_problems_at` | `vgate.py` | `layout.py` |
| `_follow_depends` | `dent.py` | `archmap.py` |
| `_foreign` | `gbrun.py` | `guard_bash.py` |
| `_grep_paths` | `gbsecret.py` | `guard_bash.py` |
| `_guarded` | `lmpure.py` | `libmap.py` |
| `_guards` | `dent.py` | `archmap.py` |
| `_guess_entry` | `dguess.py` | `archmap.py` |
| `_guess_test` | `dguess.py` | `archmap.py` |
| `_handler_names` | `lmeng.py` | `libmap.py` |
| `_has_default` | `apischema.py` | `archmap.py` |
| `_has_raise` | `lmeng.py` | `libmap.py` |
| `_head` | `dmcheck.py` | `deploymap.py` |
| `_helpers` | `aftest.py` | `archfacts.py` |
| `_hints` | `dmcheck.py` | `deploymap.py` |
| `_index_keys` | `dmnosql.py` | `datamodel.py` |
| `_infra_kinds` | `anchor.py` | `archmap.py` |
| `_internal_edges` | `graph.py` | `archmap.py` |
| `_interp_key` | `gbrun.py` | `guard_bash.py` |
| `_is_bool_ann` | `lmeng.py` | `libmap.py` |
| `_is_list_ann` | `lmeng.py` | `libmap.py` |
| `_is_protocol` | `lmport.py` | `libmap.py` |
| `_kind` | `afcard.py` | `archfacts.py` |
| `_kw` | `dmsql.py` | `datamodel.py` |
| `_layout` | `discodec.py` | `discover.py` |
| `_legacy_package_hash` | `afcard.py` | `archfacts.py` |
| `_map` | `nsyaml.py` | `bin/nightshift` |
| `_mark_phases` | `plangate.py` | `plan.py` |
| `_match` | `lmpure.py` | `libmap.py` |
| `_max_lines` | `anchor.py` | `archmap.py` |
| `_meths` | `lmport.py` | `libmap.py` |
| `_mods` | `lmpure.py` | `libmap.py` |
| `_name` | `dmsql.py` | `datamodel.py` |
| `_name_lone_site` | `dmcheck.py` | `deploymap.py` |
| `_named` | `lookup.py` | `archmap.py` |
| `_names` | `aftest.py` | `archfacts.py` |
| `_no_descriptions` | `flowcheck.py` | `archmap.py` |
| `_no_lines` | `afwrite.py` | `archfacts.py` |
| `_nocomment` | `dmsvc.py` | `deploymap.py` |
| `_not_deployed` | `dmcheck.py` | `deploymap.py` |
| `_outside_refs` | `afcard.py` | `archfacts.py` |
| `_path_match` | `aftest.py` | `archfacts.py` |
| `_path_tests` | `dflow.py` | `archmap.py` |
| `_paths` | `gbdeploy.py` | `guard_bash.py` |
| `_pick` | `dflow.py` | `archmap.py` |
| `_pkg_class` | `lmeng.py` | `libmap.py` |
| `_pkg_mods` | `afcard.py` | `archfacts.py` |
| `_port` | `dmsvc.py` | `deploymap.py` |
| `_ports` | `afcard.py` | `archfacts.py` |
| `_prefix_of` | `gbdeploy.py` | `guard_bash.py` |
| `_q` | `testrun.py` | `archmap.py` |
| `_qualnames` | `lmpure.py` | `libmap.py` |
| `_raises` | `afcard.py` | `archfacts.py` |
| `_reached` | `lmlayer.py` | `libmap.py` |
| `_read` | `dmread.py` | `deploymap.py` |
| `_read_body` | `dmnosql.py` | `datamodel.py` |
| `_ref_like` | `gbrun.py` | `guard_bash.py` |
| `_return_names` | `lmeng.py` | `libmap.py` |
| `_safe_grep_short` | `gbsecret.py` | `guard_bash.py` |
| `_scalar` | `nsyaml.py` | `bin/nightshift` |
| `_sccs` | `graph.py` | `archmap.py` |
| `_schema_fields` | `apischema.py` | `archmap.py` |
| `_segments` | `aftest.py` | `archfacts.py` |
| `_self_store` | `lmeng.py` | `libmap.py` |
| `_seq` | `nsyaml.py` | `bin/nightshift` |
| `_short` | `stwalk.py` | `archmap.py` |
| `_sig` | `lookup.py` | `archmap.py` |
| `_signatures` | `impact.py` | `archmap.py` |
| `_skips` | `claims.py` | `archmap.py` |
| `_span` | `graph.py` | `archmap.py` |
| `_split_flow` | `nsyaml.py` | `bin/nightshift` |
| `_split_old_flows` | `flowmigrate.py` | `archmap.py` |
| `_stdlib` | `afcard.py` | `archfacts.py` |
| `_stdlib` | `lmpure.py` | `libmap.py` |
| `_strip_comment` | `nsyaml.py` | `bin/nightshift` |
| `_tablename` | `dmsql.py` | `datamodel.py` |
| `_targets` | `dent.py` | `archmap.py` |
| `_test_bodies` | `claims.py` | `archmap.py` |
| `_test_claims` | `claims.py` | `archmap.py` |
| `_test_command` | `discomap.py` | `discover.py` |
| `_test_funcs` | `aftest.py` | `archfacts.py` |
| `_test_words` | `dguess.py` | `archmap.py` |
| `_tests_feature` | `dflow.py` | `archmap.py` |
| `_type_members` | `apischema.py` | `archmap.py` |
| `_type_only` | `graph.py` | `archmap.py` |
| `_unread` | `dmnosql.py` | `datamodel.py` |
| `_unwrap` | `dmsql.py` | `datamodel.py` |
| `_values` | `gbsecret.py` | `guard_bash.py` |
| `_walk` | `dmread.py` | `deploymap.py` |
| `_whole_suite` | `impact.py` | `archmap.py` |
| `_wire_name` | `apischema.py` | `archmap.py` |
| `_word` | `dmnosql.py` | `datamodel.py` |
| `_words` | `afrun.py` | `archfacts.py` |
| `_write_reviews` | `afreview.py` | `archfacts.py` |
| `active_overlap` | `nsproject.py` | `bin/nightshift` |
| `alembic_check_missing` | `data.py` | `layout.py` |
| `alembic_ini` | `rules.py` | `layout.py` |
| `alembic_ini_text` | `rules.py` | `layout.py` |
| `allowed_external` | `lmpure.py` | `libmap.py` |
| `am_self` | `anchor.py` | `archmap.py` |
| `anchor` | `anchor.py` | `archmap.py` |
| `ann` | `discoinv.py` | `discover.py` |
| `api` | `lookup.py` | `archmap.py` |
| `api_schema_violations` | `rules.py` | `layout.py` |
| `app_dir_ok` | `dmskel.py` | `deploymap.py` |
| `app_folder` | `apps.py` | `layout.py` |
| `app_home` | `rules.py` | `layout.py` |
| `app_of` | `nsproject.py` | `bin/nightshift` |
| `app_prefix` | `nsrisk.py` | `bin/nightshift` |
| `app_role` | `dmread.py` | `deploymap.py` |
| `app_roots` | `apps.py` | `layout.py` |
| `app_scopes` | `scown.py` | `layout.py` |
| `app_standard` | `apps.py` | `layout.py` |
| `app_test_command` | `nsproject.py` | `bin/nightshift` |
| `apply_writes` | `migrate.py` | `layout.py` |
| `approval` | `planwrite.py` | `plan.py` |
| `approve` | `afreview.py` | `archfacts.py` |
| `arch_root` | `nsplan.py` | `bin/nightshift` |
| `arch_skeleton` | `apps.py` | `layout.py` |
| `archive_phases` | `nsarchive.py` | `bin/nightshift` |
| `areas_of` | `nsgate.py` | `bin/nightshift` |
| `attr_types` | `aftest.py` | `archfacts.py` |
| `auth_doc` | `afauth.py` | `archfacts.py` |
| `auth_of` | `afentry.py` | `archfacts.py` |
| `backlog_add` | `planbacklog.py` | `plan.py` |
| `backlog_due` | `planbacklog.py` | `plan.py` |
| `backlog_gate` | `planbacklog.py` | `plan.py` |
| `backlog_items` | `planbacklog.py` | `plan.py` |
| `backlog_line` | `planbacklog.py` | `plan.py` |
| `backlog_save` | `planbacklog.py` | `plan.py` |
| `base_index` | `impact.py` | `archmap.py` |
| `base_reader` | `impact.py` | `archmap.py` |
| `base_rels` | `impact.py` | `archmap.py` |
| `baseline` | `check.py` | `layout.py` |
| `baseline_key` | `baseline.py` | `archmap.py` |
| `baseline_list` | `check.py` | `layout.py` |
| `baseline_read_only` | `gbdeploy.py` | `guard_bash.py` |
| `block_span` | `dmskel.py` | `deploymap.py` |
| `block_text` | `dmskel.py` | `deploymap.py` |
| `body_facts` | `discoinv.py` | `discover.py` |
| `bound_only` | `afreview.py` | `archfacts.py` |
| `braces` | `gbsecret.py` | `guard_bash.py` |
| `branch_values` | `dguess.py` | `archmap.py` |
| `build` | `afwrite.py` | `archfacts.py` |
| `build_map` | `discomap.py` | `discover.py` |
| `build_parser` | `nscli.py` | `bin/nightshift` |
| `call_names` | `plansurface.py` | `plan.py` |
| `card_ask` | `nsarchive.py` | `bin/nightshift` |
| `card_path` | `afcard.py` | `archfacts.py` |
| `chain_order` | `anchor.py` | `archmap.py` |
| `change_kind` | `afreview.py` | `archfacts.py` |
| `changed_files` | `impact.py` | `archmap.py` |
| `changed_lines` | `mutate.py` | `layout.py` |
| `check` | `dmcheck.py` | `deploymap.py` |
| `check_compose` | `gbenv.py` | `guard_bash.py` |
| `check_deployer` | `gbdeploy.py` | `guard_bash.py` |
| `check_env` | `plansuite.py` | `plan.py` |
| `check_git_deployer` | `gbdeploy.py` | `guard_bash.py` |
| `check_git_write` | `gbenv.py` | `guard_bash.py` |
| `check_main` | `gbdecide.py` | `guard_bash.py` |
| `check_mkdir_deployer` | `gbdeploy.py` | `guard_bash.py` |
| `check_nightshift_path` | `gbdeploy.py` | `guard_bash.py` |
| `check_report` | `gbdeploy.py` | `guard_bash.py` |
| `check_segment` | `gbseg.py` | `guard_bash.py` |
| `check_test_command` | `scinit.py` | `layout.py` |
| `check_writer_git` | `gbrun.py` | `guard_bash.py` |
| `class_paths` | `nsrisk.py` | `bin/nightshift` |
| `classify` | `dmspec.py` | `deploymap.py` |
| `clean_file` | `nsproject.py` | `bin/nightshift` |
| `cli_entries` | `dent.py` | `archmap.py` |
| `client_roles` | `rules.py` | `layout.py` |
| `client_warnings` | `rules.py` | `layout.py` |
| `close_gate` | `plangate.py` | `plan.py` |
| `close_problems` | `nsclose.py` | `bin/nightshift` |
| `closing_section` | `nsarchive.py` | `bin/nightshift` |
| `cmd_advance` | `plangate.py` | `plan.py` |
| `cmd_approve` | `nslife.py` | `bin/nightshift` |
| `cmd_archive` | `nsarchive.py` | `bin/nightshift` |
| `cmd_area` | `nsgate.py` | `bin/nightshift` |
| `cmd_assume` | `plangate.py` | `plan.py` |
| `cmd_beat` | `nslife.py` | `bin/nightshift` |
| `cmd_block` | `nslife.py` | `bin/nightshift` |
| `cmd_cancel` | `nsclose.py` | `bin/nightshift` |
| `cmd_claim` | `nsopen.py` | `bin/nightshift` |
| `cmd_close` | `nsclose.py` | `bin/nightshift` |
| `cmd_decisions` | `nsdecide.py` | `bin/nightshift` |
| `cmd_digest` | `nsdigest.py` | `bin/nightshift` |
| `cmd_discover` | `nsengine.py` | `bin/nightshift` |
| `cmd_env` | `nsengine.py` | `bin/nightshift` |
| `cmd_flag` | `nsnext.py` | `bin/nightshift` |
| `cmd_gate` | `nsgate.py` | `bin/nightshift` |
| `cmd_init` | `plangate.py` | `plan.py` |
| `cmd_issue` | `nsengine.py` | `bin/nightshift` |
| `cmd_layout` | `nsengine.py` | `bin/nightshift` |
| `cmd_next` | `nsnext.py` | `bin/nightshift` |
| `cmd_open` | `nsopen.py` | `bin/nightshift` |
| `cmd_plan` | `nsnext.py` | `bin/nightshift` |
| `cmd_reject` | `nslife.py` | `bin/nightshift` |
| `cmd_report` | `nslife.py` | `bin/nightshift` |
| `cmd_rescope` | `nsopen.py` | `bin/nightshift` |
| `cmd_round` | `nslife.py` | `bin/nightshift` |
| `cmd_scope` | `nsgate.py` | `bin/nightshift` |
| `cmd_shape` | `nsengine.py` | `bin/nightshift` |
| `cmd_show` | `nsdecide.py` | `bin/nightshift` |
| `cmd_status` | `nsdecide.py` | `bin/nightshift` |
| `cmd_take` | `nsnext.py` | `bin/nightshift` |
| `cmd_triage` | `plancli.py` | `plan.py` |
| `cmd_unowned` | `nsgate.py` | `bin/nightshift` |
| `code_collections` | `dmnosql.py` | `datamodel.py` |
| `code_command` | `vcode.py` | `layout.py` |
| `code_line_set` | `graph.py` | `archmap.py` |
| `code_lines` | `graph.py` | `archmap.py` |
| `code_models` | `data.py` | `layout.py` |
| `code_only` | `rules.py` | `layout.py` |
| `code_only_roots` | `discoroots.py` | `discover.py` |
| `code_tables` | `dmsql.py` | `datamodel.py` |
| `collapse_seed` | `dmcheck.py` | `deploymap.py` |
| `command_heads` | `gbrun.py` | `guard_bash.py` |
| `commands` | `dmcheck.py` | `deploymap.py` |
| `compose_services` | `data.py` | `layout.py` |
| `concept_lines` | `anchor.py` | `archmap.py` |
| `concept_map` | `anchor.py` | `archmap.py` |
| `concepts_block` | `afcard.py` | `archfacts.py` |
| `content_violations` | `rules.py` | `layout.py` |
| `contract_binding_problems` | `rules.py` | `layout.py` |
| `contract_changes` | `gates.py` | `archmap.py` |
| `contract_changes` | `nsclose.py` | `bin/nightshift` |
| `contract_rules` | `rules.py` | `layout.py` |
| `contract_violations` | `rules.py` | `layout.py` |
| `core_warnings` | `rules.py` | `layout.py` |
| `covered` | `flowcheck.py` | `archmap.py` |
| `create_lock` | `nsproject.py` | `bin/nightshift` |
| `crossings` | `lmlayer.py` | `libmap.py` |
| `current_phases` | `planbacklog.py` | `plan.py` |
| `cycles` | `lmlayer.py` | `libmap.py` |
| `data_classes` | `discoroles.py` | `discover.py` |
| `data_diff` | `data.py` | `layout.py` |
| `data_gaps` | `data.py` | `layout.py` |
| `data_problems` | `data.py` | `layout.py` |
| `db_warnings` | `dmread.py` | `deploymap.py` |
| `debug_gate_warnings` | `rules.py` | `layout.py` |
| `decide` | `gbdecide.py` | `guard_bash.py` |
| `decision_applies` | `nsdecide.py` | `bin/nightshift` |
| `decision_problems` | `data.py` | `layout.py` |
| `decision_rows` | `discodec.py` | `discover.py` |
| `declared_apps` | `scown.py` | `layout.py` |
| `defer_owner` | `vgate.py` | `layout.py` |
| `deferred_flow` | `vgate.py` | `layout.py` |
| `defines` | `plansurface.py` | `plan.py` |
| `degraded_gaps` | `lmeng.py` | `libmap.py` |
| `dependency_branches` | `nsplan.py` | `bin/nightshift` |
| `deploy_detect` | `deploy.py` | `layout.py` |
| `deploy_init` | `deploy.py` | `layout.py` |
| `deploy_kind` | `gbdeploy.py` | `guard_bash.py` |
| `deploy_report` | `deploy.py` | `layout.py` |
| `deploy_source` | `data.py` | `layout.py` |
| `deps_of` | `discoroots.py` | `discover.py` |
| `described_only` | `afreview.py` | `archfacts.py` |
| `detect_apps` | `dmskel.py` | `deploymap.py` |
| `diff` | `dmdiff.py` | `datamodel.py` |
| `discover` | `apps.py` | `layout.py` |
| `docs_to_review` | `nsclose.py` | `bin/nightshift` |
| `docstring_violations` | `rules.py` | `layout.py` |
| `done_of` | `planwrite.py` | `plan.py` |
| `draft` | `dflow.py` | `archmap.py` |
| `draft` | `dmdiff.py` | `datamodel.py` |
| `draft_data` | `data.py` | `layout.py` |
| `draft_files` | `dflow.py` | `archmap.py` |
| `drift` | `afwrite.py` | `archfacts.py` |
| `drift_warnings` | `dmread.py` | `deploymap.py` |
| `drop_stale` | `nsdecide.py` | `bin/nightshift` |
| `dump_yaml` | `nsyaml.py` | `bin/nightshift` |
| `edit_list` | `data.py` | `layout.py` |
| `emit` | `planwrite.py` | `plan.py` |
| `endpoints` | `testrun.py` | `archmap.py` |
| `engine_warnings` | `rules.py` | `layout.py` |
| `ensure_ownership` | `scown.py` | `layout.py` |
| `entities` | `dmyaml.py` | `datamodel.py` |
| `entity_line` | `dmyaml.py` | `datamodel.py` |
| `entries` | `dent.py` | `archmap.py` |
| `entries_doc` | `afentry.py` | `archfacts.py` |
| `entry_errors` | `dguess.py` | `archmap.py` |
| `entry_feature` | `dent.py` | `archmap.py` |
| `entry_map` | `anchor.py` | `archmap.py` |
| `entry_packages` | `plansurface.py` | `plan.py` |
| `entry_tests` | `aftest.py` | `archfacts.py` |
| `env_down` | `testrun.py` | `archmap.py` |
| `env_down` | `plansuite.py` | `plan.py` |
| `env_guard` | `gbenv.py` | `guard_bash.py` |
| `env_hint` | `vcode.py` | `layout.py` |
| `env_name` | `gbsecret.py` | `guard_bash.py` |
| `env_reads` | `dmread.py` | `deploymap.py` |
| `env_token` | `gbsecret.py` | `guard_bash.py` |
| `error_codes` | `routes.py` | `archmap.py` |
| `errors_of` | `lookup.py` | `archmap.py` |
| `evidence` | `reqs.py` | `layout.py` |
| `evidence_lines` | `reqs.py` | `layout.py` |
| `exact_exists` | `rules.py` | `layout.py` |
| `example_keys` | `dmread.py` | `deploymap.py` |
| `except_violations` | `rules.py` | `layout.py` |
| `except_warnings` | `rules.py` | `layout.py` |
| `excepted` | `rules.py` | `layout.py` |
| `exclusion_values` | `gbenv.py` | `guard_bash.py` |
| `existing_code` | `apps.py` | `layout.py` |
| `exit_command` | `plansuite.py` | `plan.py` |
| `exit_tests` | `plangate.py` | `plan.py` |
| `feature_view` | `cli.py` | `layout.py` |
| `file_risk` | `nsrisk.py` | `bin/nightshift` |
| `files` | `dmsug.py` | `deploymap.py` |
| `fill_gates` | `scown.py` | `layout.py` |
| `find` | `lookup.py` | `archmap.py` |
| `find_method` | `stsync.py` | `archmap.py` |
| `find_root` | `nsproject.py` | `bin/nightshift` |
| `find_service_method` | `dent.py` | `archmap.py` |
| `first_line` | `discoio.py` | `discover.py` |
| `flag_need` | `nsnext.py` | `bin/nightshift` |
| `flag_target` | `planbacklog.py` | `plan.py` |
| `flow_changes` | `gates.py` | `archmap.py` |
| `flow_code_concept` | `stsync.py` | `archmap.py` |
| `flow_diff` | `vcode.py` | `layout.py` |
| `flow_file_of` | `flowload.py` | `archmap.py` |
| `flow_file_parts` | `flowload.py` | `archmap.py` |
| `flow_file_warnings` | `flowload.py` | `archmap.py` |
| `flow_gaps` | `plangate.py` | `plan.py` |
| `flow_hash` | `afreview.py` | `archfacts.py` |
| `flow_id` | `planwrite.py` | `plan.py` |
| `flow_of` | `afentry.py` | `archfacts.py` |
| `flow_place_warnings` | `flowcheck.py` | `archmap.py` |
| `flow_review_states` | `afreview.py` | `archfacts.py` |
| `flow_surface` | `plansurface.py` | `plan.py` |
| `flow_view` | `flowview.py` | `archmap.py` |
| `flows_dir` | `nsnext.py` | `bin/nightshift` |
| `foreign` | `lmpure.py` | `libmap.py` |
| `foreign_ref` | `gbrun.py` | `guard_bash.py` |
| `fr_errors` | `reqs.py` | `layout.py` |
| `from_merged` | `nsplan.py` | `bin/nightshift` |
| `full_entry_owned` | `flowcheck.py` | `archmap.py` |
| `gap_text` | `plangate.py` | `plan.py` |
| `gate_defer` | `vgate.py` | `layout.py` |
| `gate_line` | `nsproject.py` | `bin/nightshift` |
| `gate_missing` | `plansuite.py` | `plan.py` |
| `gate_step` | `plansuite.py` | `plan.py` |
| `git` | `nsproject.py` | `bin/nightshift` |
| `git_toplevel` | `rules.py` | `layout.py` |
| `glob_match` | `nsproject.py` | `bin/nightshift` |
| `graph` | `lmlayer.py` | `libmap.py` |
| `group_moves` | `dmcheck.py` | `deploymap.py` |
| `guess` | `dmsug.py` | `deploymap.py` |
| `head_and_dirty` | `nsproject.py` | `bin/nightshift` |
| `heavier` | `planbacklog.py` | `plan.py` |
| `helpers` | `lmpure.py` | `libmap.py` |
| `hint_for` | `gbdecide.py` | `guard_bash.py` |
| `impact` | `impact.py` | `archmap.py` |
| `import_violations` | `rules.py` | `layout.py` |
| `impurities` | `lmpure.py` | `libmap.py` |
| `in_app` | `nsproject.py` | `bin/nightshift` |
| `in_scope` | `nsproject.py` | `bin/nightshift` |
| `infra_brief` | `data.py` | `layout.py` |
| `ini_get` | `migrate.py` | `layout.py` |
| `ini_set` | `migrate.py` | `layout.py` |
| `init` | `scinit.py` | `layout.py` |
| `inline_code` | `gbrun.py` | `guard_bash.py` |
| `inner_migration_dirs` | `rules.py` | `layout.py` |
| `is_client` | `rules.py` | `layout.py` |
| `is_deploy_file` | `dmspec.py` | `deploymap.py` |
| `is_flow_contract` | `nsrisk.py` | `bin/nightshift` |
| `is_nightshift_env` | `gbenv.py` | `guard_bash.py` |
| `is_secret` | `gbsecret.py` | `guard_bash.py` |
| `is_seed` | `gbdeploy.py` | `guard_bash.py` |
| `job_apps` | `nsdecide.py` | `bin/nightshift` |
| `job_gate` | `vgate.py` | `layout.py` |
| `job_root` | `nsproject.py` | `bin/nightshift` |
| `kebab` | `dmsug.py` | `deploymap.py` |
| `key_line` | `dmskel.py` | `deploymap.py` |
| `keys_of` | `dmyaml.py` | `datamodel.py` |
| `kind` | `lmport.py` | `libmap.py` |
| `known_heads` | `gbsplit.py` | `guard_bash.py` |
| `latest_report` | `nsproject.py` | `bin/nightshift` |
| `layering` | `lmlayer.py` | `libmap.py` |
| `layout_check` | `discomap.py` | `discover.py` |
| `levels` | `lmlayer.py` | `libmap.py` |
| `lib_anchor` | `anchor.py` | `archmap.py` |
| `lib_block` | `afcard.py` | `archfacts.py` |
| `lib_violations` | `rules.py` | `layout.py` |
| `link_dependencies` | `nsproject.py` | `bin/nightshift` |
| `load` | `discoio.py` | `discover.py` |
| `load_answers` | `discodec.py` | `discover.py` |
| `load_baseline` | `baseline.py` | `archmap.py` |
| `load_card` | `afcard.py` | `archfacts.py` |
| `load_flows` | `flowload.py` | `archmap.py` |
| `load_reviews` | `afreview.py` | `archfacts.py` |
| `local_app_dir` | `scown.py` | `layout.py` |
| `lock_missing` | `plansuite.py` | `plan.py` |
| `loose_branches` | `nsarchive.py` | `bin/nightshift` |
| `main` | `nscli.py` | `bin/nightshift` |
| `main` | `discocli.py` | `discover.py` |
| `main` | `plancli.py` | `plan.py` |
| `main_baseline` | `check.py` | `layout.py` |
| `main_checkout` | `check.py` | `layout.py` |
| `main_tests_run` | `check.py` | `layout.py` |
| `manual_merges` | `nsarchive.py` | `bin/nightshift` |
| `mapped_apps` | `apps.py` | `layout.py` |
| `match` | `dmdiff.py` | `datamodel.py` |
| `match_route` | `routes.py` | `archmap.py` |
| `match_steps` | `stsync.py` | `archmap.py` |
| `meaning_warnings` | `reqs.py` | `layout.py` |
| `merge_branches` | `nsplan.py` | `bin/nightshift` |
| `merge_into_root` | `nsclose.py` | `bin/nightshift` |
| `merge_state` | `nsclose.py` | `bin/nightshift` |
| `merged_elsewhere` | `nsnext.py` | `bin/nightshift` |
| `middleware` | `afauth.py` | `archfacts.py` |
| `migrate` | `migrate.py` | `layout.py` |
| `migrate_flows` | `flowmigrate.py` | `archmap.py` |
| `migration_gap` | `data.py` | `layout.py` |
| `migration_move` | `migrate.py` | `layout.py` |
| `migration_note` | `nsclose.py` | `bin/nightshift` |
| `migration_root` | `rules.py` | `layout.py` |
| `migration_warnings` | `rules.py` | `layout.py` |
| `mirror_dirs` | `routes.py` | `archmap.py` |
| `missing_path_problems` | `nsrisk.py` | `bin/nightshift` |
| `module_const` | `routes.py` | `archmap.py` |
| `module_name` | `discoinv.py` | `discover.py` |
| `move_conflicts` | `dmcheck.py` | `deploymap.py` |
| `moves` | `dmcheck.py` | `deploymap.py` |
| `mutants` | `mutate.py` | `layout.py` |
| `mutate` | `mutate.py` | `layout.py` |
| `mutate_lines` | `mutate.py` | `layout.py` |
| `mutation_lines` | `plangate.py` | `plan.py` |
| `name_violations` | `rules.py` | `layout.py` |
| `need_of` | `nsnext.py` | `bin/nightshift` |
| `needless_round` | `nslife.py` | `bin/nightshift` |
| `newly_bound` | `gates.py` | `archmap.py` |
| `next_backlog_id` | `planbacklog.py` | `plan.py` |
| `nightshift_repo_slug` | `gbdecide.py` | `guard_bash.py` |
| `node_id` | `routes.py` | `archmap.py` |
| `norm` | `discoio.py` | `discover.py` |
| `norm` | `check.py` | `layout.py` |
| `op_signatures` | `impact.py` | `archmap.py` |
| `op_tests` | `aftest.py` | `archfacts.py` |
| `open_record` | `nsproject.py` | `bin/nightshift` |
| `out_of_scope` | `nsproject.py` | `bin/nightshift` |
| `outside_migrations` | `rules.py` | `layout.py` |
| `outside_names` | `lmport.py` | `libmap.py` |
| `own_base` | `nsplan.py` | `bin/nightshift` |
| `owners` | `routes.py` | `archmap.py` |
| `ownership_draft` | `scown.py` | `layout.py` |
| `ownership_home` | `scown.py` | `layout.py` |
| `owns` | `dmyaml.py` | `datamodel.py` |
| `owns_move` | `migrate.py` | `layout.py` |
| `owns_violations` | `routes.py` | `archmap.py` |
| `p4_text` | `dmsug.py` | `deploymap.py` |
| `package_card` | `afcard.py` | `archfacts.py` |
| `package_defs` | `plansurface.py` | `plan.py` |
| `package_hash` | `afcard.py` | `archfacts.py` |
| `package_violations` | `rules.py` | `layout.py` |
| `packages` | `afcard.py` | `archfacts.py` |
| `packages` | `lmpure.py` | `libmap.py` |
| `params` | `discoinv.py` | `discover.py` |
| `parse_file` | `discoinv.py` | `discover.py` |
| `parse_spec` | `dmspec.py` | `deploymap.py` |
| `parse_stamp` | `nsproject.py` | `bin/nightshift` |
| `parse_yaml` | `nsyaml.py` | `bin/nightshift` |
| `parser` | `plancli.py` | `plan.py` |
| `password_violations` | `rules.py` | `layout.py` |
| `path_areas` | `nsrisk.py` | `bin/nightshift` |
| `path_problems` | `check.py` | `layout.py` |
| `paths_overlap` | `nsproject.py` | `bin/nightshift` |
| `phase_docs` | `plansuite.py` | `plan.py` |
| `phase_due` | `data.py` | `layout.py` |
| `phase_mutation` | `plangate.py` | `plan.py` |
| `phase_no` | `planwrite.py` | `plan.py` |
| `phase_summary` | `nsarchive.py` | `bin/nightshift` |
| `placement_violations` | `rules.py` | `layout.py` |
| `plan` | `impact.py` | `archmap.py` |
| `plan_approval` | `nslife.py` | `bin/nightshift` |
| `plan_brief` | `data.py` | `layout.py` |
| `plan_choice` | `apps.py` | `layout.py` |
| `plan_choice_problem` | `apps.py` | `layout.py` |
| `plan_deferred` | `nsplan.py` | `bin/nightshift` |
| `plan_lost` | `planbacklog.py` | `plan.py` |
| `plan_root` | `apps.py` | `layout.py` |
| `plan_sync` | `nsplan.py` | `bin/nightshift` |
| `plan_task` | `nsplan.py` | `bin/nightshift` |
| `port_swallows` | `lmeng.py` | `libmap.py` |
| `ports` | `lmport.py` | `libmap.py` |
| `present` | `flowcheck.py` | `archmap.py` |
| `problems` | `dmyaml.py` | `datamodel.py` |
| `process_secret_warnings` | `rules.py` | `layout.py` |
| `product_check` | `apps.py` | `layout.py` |
| `production_gate_warnings` | `rules.py` | `layout.py` |
| `project_commands` | `gbsplit.py` | `guard_bash.py` |
| `published` | `apischema.py` | `archmap.py` |
| `purity` | `lmpure.py` | `libmap.py` |
| `purpose` | `dmspec.py` | `deploymap.py` |
| `py_imports` | `rules.py` | `layout.py` |
| `python_source_root` | `discoroots.py` | `discover.py` |
| `raw_check` | `check.py` | `layout.py` |
| `read` | `dmyaml.py` | `datamodel.py` |
| `read_decisions` | `nsdecide.py` | `bin/nightshift` |
| `read_decisions_file` | `nsdecide.py` | `bin/nightshift` |
| `read_manifest` | `nsproject.py` | `bin/nightshift` |
| `read_resources` | `data.py` | `layout.py` |
| `rebound_tests` | `afreview.py` | `archfacts.py` |
| `record_gate` | `nsgate.py` | `bin/nightshift` |
| `record_review` | `afreview.py` | `archfacts.py` |
| `recursive_env_leak` | `gbenv.py` | `guard_bash.py` |
| `refresh_derived` | `nsclose.py` | `bin/nightshift` |
| `register` | `scown.py` | `layout.py` |
| `registry_problems` | `nsplan.py` | `bin/nightshift` |
| `rehash_reviews` | `afreview.py` | `archfacts.py` |
| `related_decisions` | `nsdecide.py` | `bin/nightshift` |
| `relink` | `nsopen.py` | `bin/nightshift` |
| `render_index` | `planwrite.py` | `plan.py` |
| `render_phase` | `planwrite.py` | `plan.py` |
| `repo_files` | `discoio.py` | `discover.py` |
| `repo_path` | `apps.py` | `layout.py` |
| `reqs_summary` | `reqs.py` | `layout.py` |
| `require_test` | `nsproject.py` | `bin/nightshift` |
| `required` | `dmspec.py` | `deploymap.py` |
| `requirement_problems` | `reqs.py` | `layout.py` |
| `requires_for` | `nsproject.py` | `bin/nightshift` |
| `rescope` | `nsopen.py` | `bin/nightshift` |
| `rescope_from_ownership` | `nsopen.py` | `bin/nightshift` |
| `resolve_app` | `apps.py` | `layout.py` |
| `resource_add` | `data.py` | `layout.py` |
| `resource_file` | `data.py` | `layout.py` |
| `resource_inputs` | `data.py` | `layout.py` |
| `resource_warnings` | `data.py` | `layout.py` |
| `restore_mutation` | `mutate.py` | `layout.py` |
| `resume_dependency` | `nsplan.py` | `bin/nightshift` |
| `review_states` | `afcard.py` | `archfacts.py` |
| `reviewer_model` | `nsrisk.py` | `bin/nightshift` |
| `rg_globs` | `gbsecret.py` | `guard_bash.py` |
| `role_of` | `discoroles.py` | `discover.py` |
| `role_scripts` | `dmread.py` | `deploymap.py` |
| `roles_defined` | `dmread.py` | `deploymap.py` |
| `root_branch` | `nsclose.py` | `bin/nightshift` |
| `route_flow` | `discoreport.py` | `discover.py` |
| `routes` | `routes.py` | `archmap.py` |
| `rules` | `lmpure.py` | `libmap.py` |
| `run` | `discocli.py` | `discover.py` |
| `run_broken` | `testrun.py` | `archmap.py` |
| `run_kind` | `afsuite.py` | `archfacts.py` |
| `run_limited` | `nsgate.py` | `bin/nightshift` |
| `run_suite` | `plansuite.py` | `plan.py` |
| `run_tests` | `testrun.py` | `archmap.py` |
| `runtime_doc` | `afrun.py` | `archfacts.py` |
| `runtime_processes` | `data.py` | `layout.py` |
| `satisfies_map` | `reqs.py` | `layout.py` |
| `save` | `discoio.py` | `discover.py` |
| `scaffold` | `scinit.py` | `layout.py` |
| `scc` | `discoasis.py` | `discover.py` |
| `scenario_notes` | `deploy.py` | `layout.py` |
| `schema_breaks` | `apischema.py` | `archmap.py` |
| `schema_problems` | `flowcheck.py` | `archmap.py` |
| `secret_files` | `dmsug.py` | `deploymap.py` |
| `self_test` | `gbtest.py` | `guard_bash.py` |
| `sensitive_lib_contract_errors` | `rules.py` | `layout.py` |
| `served_errors` | `dguess.py` | `archmap.py` |
| `service_cycles` | `graph.py` | `archmap.py` |
| `services_for_port` | `dmsvc.py` | `deploymap.py` |
| `services_in` | `dmsvc.py` | `deploymap.py` |
| `set_block` | `dmskel.py` | `deploymap.py` |
| `shell_text` | `gbenv.py` | `guard_bash.py` |
| `show_for` | `nsdecide.py` | `bin/nightshift` |
| `skeleton` | `dmskel.py` | `deploymap.py` |
| `skipped_tests` | `plansuite.py` | `plan.py` |
| `slugify` | `nsproject.py` | `bin/nightshift` |
| `split_segments` | `gbsplit.py` | `guard_bash.py` |
| `split_verified` | `afsuite.py` | `archfacts.py` |
| `sql_concat_violations` | `rules.py` | `layout.py` |
| `src_pkgs` | `impact.py` | `archmap.py` |
| `stage_asis` | `discoasis.py` | `discover.py` |
| `stage_graph` | `discograph.py` | `discover.py` |
| `stage_groups` | `discogroups.py` | `discover.py` |
| `stage_inventory` | `discoinv.py` | `discover.py` |
| `stage_map` | `lmport.py` | `libmap.py` |
| `stage_mapping` | `discomap.py` | `discover.py` |
| `stage_report` | `discoreport.py` | `discover.py` |
| `stage_roles` | `discoroles.py` | `discover.py` |
| `stage_roots` | `discoroots.py` | `discover.py` |
| `stages` | `lmpure.py` | `libmap.py` |
| `stale_after_answers` | `discocli.py` | `discover.py` |
| `stamp` | `nsproject.py` | `bin/nightshift` |
| `state_assigns` | `lmeng.py` | `libmap.py` |
| `state_hit` | `gbsplit.py` | `guard_bash.py` |
| `status` | `discocli.py` | `discover.py` |
| `step_matches` | `stsync.py` | `archmap.py` |
| `step_target` | `stout.py` | `archmap.py` |
| `step_text` | `stsync.py` | `archmap.py` |
| `strictest` | `nsrisk.py` | `bin/nightshift` |
| `subcommand` | `gbsplit.py` | `guard_bash.py` |
| `suggest` | `dmsug.py` | `deploymap.py` |
| `suggest_workflow` | `dmsug.py` | `deploymap.py` |
| `surface` | `lmport.py` | `libmap.py` |
| `surface_breaks` | `vsurf.py` | `layout.py` |
| `surface_home` | `scown.py` | `layout.py` |
| `surface_move` | `migrate.py` | `layout.py` |
| `surface_ops` | `afcard.py` | `archfacts.py` |
| `surface_tests` | `afcard.py` | `archfacts.py` |
| `sync_flow` | `vcode.py` | `layout.py` |
| `sync_flow_text` | `stsync.py` | `archmap.py` |
| `synced_steps` | `stsync.py` | `archmap.py` |
| `system_map` | `data.py` | `layout.py` |
| `system_map_violations` | `data.py` | `layout.py` |
| `task_area` | `nsrisk.py` | `bin/nightshift` |
| `task_need` | `nsnext.py` | `bin/nightshift` |
| `task_risk` | `nsrisk.py` | `bin/nightshift` |
| `templates` | `sctpl.py` | `layout.py` |
| `tenancy` | `rules.py` | `layout.py` |
| `test_changes` | `claims.py` | `archmap.py` |
| `test_command` | `scinit.py` | `layout.py` |
| `test_files` | `aftest.py` | `archfacts.py` |
| `test_index` | `routes.py` | `archmap.py` |
| `test_services` | `dmsvc.py` | `deploymap.py` |
| `test_tree_warnings` | `check.py` | `layout.py` |
| `tests_doc` | `afsuite.py` | `archfacts.py` |
| `tests_only` | `afreview.py` | `archfacts.py` |
| `tests_root` | `routes.py` | `archmap.py` |
| `tests_root` | `nsproject.py` | `bin/nightshift` |
| `the_plan` | `nsplan.py` | `bin/nightshift` |
| `tier_gates` | `plangate.py` | `plan.py` |
| `tracked` | `dmsug.py` | `deploymap.py` |
| `ts_docstring_violations` | `rules.py` | `layout.py` |
| `ts_imports` | `rules.py` | `layout.py` |
| `type_name` | `discograph.py` | `discover.py` |
| `ui_command` | `vsurf.py` | `layout.py` |
| `ui_gate` | `vsurf.py` | `layout.py` |
| `uncommitted` | `nsnext.py` | `bin/nightshift` |
| `unit_entries` | `dent.py` | `archmap.py` |
| `unmerged_failures` | `nsclose.py` | `bin/nightshift` |
| `unplan` | `scown.py` | `layout.py` |
| `unplanned_text` | `scown.py` | `layout.py` |
| `unquoted_paren` | `gbenv.py` | `guard_bash.py` |
| `untested_surface` | `vsurf.py` | `layout.py` |
| `unwrap` | `gbsplit.py` | `guard_bash.py` |
| `users_of` | `afcard.py` | `archfacts.py` |
| `versions` | `afcard.py` | `archfacts.py` |
| `walk_own` | `rules.py` | `layout.py` |
| `was_before` | `vgate.py` | `layout.py` |
| `wdir` | `discoio.py` | `discover.py` |
| `who_default` | `nsproject.py` | `bin/nightshift` |
| `widen` | `nsopen.py` | `bin/nightshift` |
| `with_version` | `afcard.py` | `archfacts.py` |
| `without_work` | `gbdeploy.py` | `guard_bash.py` |
| `word` | `planwrite.py` | `plan.py` |
| `work_summary` | `nsarchive.py` | `bin/nightshift` |
| `work_worktree` | `check.py` | `layout.py` |
| `worker_entries` | `dent.py` | `archmap.py` |
| `write` | `afwrite.py` | `archfacts.py` |
| `write_atomic` | `planwrite.py` | `plan.py` |
| `write_baseline` | `baseline.py` | `archmap.py` |
| `write_decisions` | `discodec.py` | `discover.py` |
| `write_flows` | `discomap.py` | `discover.py` |
| `write_ownership` | `scown.py` | `layout.py` |
| `wt_of` | `nsplan.py` | `bin/nightshift` |
