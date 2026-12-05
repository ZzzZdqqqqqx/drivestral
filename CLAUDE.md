# Drivestral

Projet du hackathon **Ahead of Time** (Mistral × ClickHouse × Langfuse), samedi 5 décembre 2026, Paris.
**Track : OPEN TRACK, « Bring your own idea »**, axe mobilité, **demande Uber à New York**.
Brief complet : `docs/hackathon/ahead-of-time-slides.pdf`.
Plan de travail de l'équipe (architecture, backtest, schéma ClickHouse) : `docs/plan.md`.
Traçabilité Langfuse (quoi tracer, comment, scores) : `docs/langfuse.md`. **À lire avant d'écrire du code d'agent.**

> ⚠️ Limite des données : `uber_tlc_hourly` mesure la **demande** (courses), pas l'**offre** (chauffeurs disponibles). Toute recommandation de repositionnement repose sur une capacité **simulée**, et cette hypothèse doit être affichée explicitement.
> ⚠️ Le planning de `docs/plan.md` suppose une fin à 18:00. La vraie limite est **16:00** : on compresse le planning en conséquence.

## Thèse de l'événement

> Forecast, then prescribe. On ne veut pas seulement « ce qui va se passer », on veut **la phrase qu'un opérateur signerait** :
> « Repositionner 40 vélos vers les stations de Reforma avant 8 h parce que le q90 de la demande dépasse le stock, laisser le reste en l'état. »

Chaque sortie du système = **une action concrète + sa justification + l'incertitude (q10/q50/q90) à côté**.

## Données (open track)

À charger dans ClickHouse :

| Table | Contenu | Volume |
|---|---|---|
| `mexico_city_bikes` | 494 stations de vélos en libre-service (Ecobici), 2011 → 2022 | ~39 M lignes |
| `taxi_1h` | 2 428 séries horaires de taxi, 2015 | ~1,8 M lignes |
| `uber_tlc_hourly` | 262 zones de New York, janv. → juin 2015 | ~1,1 M lignes |
| `exchange_rate` | 8 devises, ~7 600 jours chacune | petit |

**Sujet retenu : Uber à New York (`uber_tlc_hourly`).** Prévoir la demande horaire par zone (262 zones TLC) avec Timestral, puis prescrire **où pré-positionner les chauffeurs** (et combien) avant les pics, avec q10/q50/q90.
Exemple de phrase cible : « Envoyer 35 chauffeurs vers Midtown Center d'ici 17 h : le q90 de demande dépasse l'offre habituelle de 30 %. Laisser Lower Manhattan en l'état. »
`taxi_1h` peut servir de signal complémentaire ou de série de validation. `mexico_city_bikes` et `exchange_rate` ne sont pas utilisés.
Toujours inspecter le schéma réel (`DESCRIBE`, `SELECT ... LIMIT`) avant d'écrire une requête : ne jamais supposer les noms de colonnes.

## Stack imposée (les 4 outils, non négociables)

| Rôle | Outil | Règle |
|---|---|---|
| Prévoir | **Timestral** (modèle de séries temporelles de Mistral, zero-shot, tourne sur CPU, appelé **depuis SQL**) | **Toutes** les prévisions et tous les scores d'anomalie viennent de Timestral. Les autres modèles ne servent que de baseline à battre. |
| Orchestrer / décider | **Mistral Large 4** (contexte de 1 M tokens) | Planifie, délègue et prend la décision finale. Des modèles Mistral plus petits sont acceptés pour les sous-agents. |
| Données / SQL | **ClickHouse** | Données brutes, **chaque prévision** (horodatage de création + taille du modèle) et **chaque sortie d'agent** y sont stockées. Le SQL fait le gros du travail. |
| Traces / évals | **Langfuse** | Chaque prompt, appel d'outil et requête SQL est tracé. Au moins **une évaluation scorée** et **le coût par run**. |

Langage, framework et librairies sont libres. LibreChat (UI déjà branchée sur ClickHouse et Langfuse) est optionnel.

## Architecture de référence

```
Mistral Large 4: orchestrateur (plan → délégation → décision)
 ├─ Agent Data       : extrait l'historique via SQL ClickHouse
 ├─ Agent Forecast   : appelle Timestral depuis SQL → q10/q50/q90 par pas
 ├─ Agent Critic     : vérifie les intervalles et la cohérence AVANT toute action
 └─ Agent Drafter    : rédige l'action (ordre de rééquilibrage, etc.) → validée par un humain
ClickHouse : brut + forecasts + sorties d'agents
Langfuse   : trace de tout, scores d'évaluation, coût par run
```

## Règles du jeu (à respecter dans tout le code)

1. **Timestral fait les prévisions.** Mistral Large 4 décide quoi prévoir et quoi en faire.
2. **Tout atterrit dans ClickHouse** : brut, forecasts (`created_at`, `model_size`), sorties d'agents.
3. **Tout apparaît dans Langfuse** : si un agent a tourné, il existe une trace.
4. **Au moins un backtest** : prévoir une fenêtre jamais vue par le modèle et chiffrer l'erreur (MAE/MAPE, couverture q10–q90). Le jury score aussi un holdout.
5. **Rien ne touche le monde réel sans supervision** : les actions vont dans un bac à sable ou attendent l'approbation d'un humain (human-in-the-loop explicite).
6. **Transparence** : distinguer clairement ce qui a été codé pendant l'événement de ce qui existait avant (voir `README.md`).

## Barème (100 pts) : « Evidence beats polish »

| Pts | Critère | Ce que ça implique pour nous |
|---|---|---|
| 25 | Qualité forecast + prescription | Backtest sur un holdout, décisions qu'un expert validerait, honnêteté sur les ratés |
| 25 | Design multi-agent | Rôles et handoffs clairs, agents qui **s'arrêtent et demandent** avant toute action risquée |
| 20 | Observabilité + évaluation | Chaque run tracé, ≥ 1 éval scorée, coût par run |
| 15 | ClickHouse à l'échelle | SQL qui fait le travail, **beaucoup de séries**, forecasts stockés |
| 15 | Décision et impact | Action réaliste d'opérateur, incertitude affichée à côté |

Une UI simple avec un backtest chiffré bat une démo léchée sans chiffres. **Prioriser les preuves, pas le polish.**

## Démo (3 min, puis 5 min devant le jury)

1. Une question ou un déclencheur live (incident injecté).
2. Le plan de l'orchestrateur et quel agent prend chaque étape.
3. Le SQL et l'appel de forecast qui produisent les chiffres.
4. La décision avec son intervalle (« 420 unités pour couvrir le q90, ou 310 à la médiane »).
5. La trace Langfuse de **ce run précis**, avec latence et coût.

Le jury vérifie systématiquement : (a) les forecasts viennent de Timestral, (b) chaque run d'agent est dans Langfuse.

## Planning du jour (hard stops)

- **12:30** : enregistrer le nom d'équipe et les membres (numéro d'équipe).
- **16:00** : **HARD STOP, soumission** : repo + courte vidéo de démo + lien du projet Langfuse.
- 17:00 : pitchs round 1 · 19:30 : finale · 20:30 : remise des prix.

## Conventions de travail

- Scope serré : une journée. Un chemin de bout en bout qui marche d'abord, puis l'élargissement à plus de séries, puis le polish.
- Secrets (clés Mistral, ClickHouse, Langfuse) uniquement dans `.env` (jamais commité), avec un `.env.example` à jour.
- Toute nouvelle table ClickHouse est versionnée en SQL dans le repo (`sql/`).
- Chaque appel LLM ou outil passe par l'instrumentation Langfuse : pas d'appel « nu ».
- Arborescence : `docs/` (brief, schémas, résultats de backtest), `sql/`, `src/` (agents), `app/` (UI éventuelle).

## Ressources

- Timestral : github.com/mistralai/timestral (poids de 837 Mo, à télécharger tôt)
- Mistral : docs.mistral.ai
- ClickHouse : clickhouse.com/docs · crédits : clickhou.se/mistral-hack-2026
- Langfuse : langfuse.com/docs (cloud.langfuse.com : SDK Python/TS ou OpenTelemetry)
- Resource pack PDF : dans le Discord Mistral (#hackathon-access)
