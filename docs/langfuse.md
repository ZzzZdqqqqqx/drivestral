# Traçabilité : Langfuse

Référence : https://langfuse.com/docs (version Markdown pour agents : https://langfuse.com/docs.md, index : https://langfuse.com/llms.txt)

Langfuse est notre couche d'**observabilité et d'évaluation** (20 points du barème) : chaque run d'agent doit y laisser une trace, et le jury vérifie ce point sur chaque démo.

## Ce qu'on utilise

| Fonction Langfuse | Usage dans Drivestral |
|---|---|
| **Traces** | Une trace par requête opérateur (« Où envoyer les chauffeurs demain 17 h ? »). Elle contient chaque appel LLM, chaque appel d'outil et chaque requête SQL ClickHouse. |
| **Observations imbriquées** | Une observation par étape : orchestrateur → Data Agent (SQL) → Forecast Agent (Timestral) → Evaluation/Critic → Decision Agent → approbation humaine. |
| **Sessions** | Elles regroupent les échanges successifs d'une même session opérateur (question, relance, approbation ou rejet). |
| **Agent Graphs** | Ils montrent le flux multi-agent en démo, en mode « Aggregated » puis « Expanded ». |
| **Timeline** | Latence par étape (SQL, inférence Timestral, LLM), à montrer à l'étape 5 de la démo. |
| **Coût et tokens** | Coût par run, exigé par le barème. Les appels Mistral sont enregistrés comme *generations*, avec modèle et usage. |
| **Scores (custom evals)** | Au moins une éval scorée par run : MAE/WAPE du backtest, couverture q10–q90, et éventuellement un LLM-as-a-judge sur la qualité de la recommandation. |
| **Prompt Management** (optionnel) | Versionner les prompts de l'orchestrateur et des agents, puis comparer les versions par score et par coût. |
| **Datasets / Experiments** (optionnel) | Rejouer un jeu de questions opérateur sur plusieurs versions de prompt ou de modèle. |

## Règles d'instrumentation

- **Aucun appel « nu »** : tout appel Mistral, Timestral ou ClickHouse passe dans un span Langfuse.
- Une requête opérateur produit **une trace racine**. Chaque agent y ajoute un span enfant, avec son rôle dans le nom (`agent.data`, `agent.forecast`, …).
- Les métadonnées de chaque forecast sont tracées : modèle Timestral (28M/209M), horizon, fenêtre de contexte, zones, et `forecast_id` stocké dans ClickHouse.
- Le `trace_id` Langfuse est stocké dans les tables ClickHouse `agent_runs` et `proposed_actions`, pour relier décision et trace.
- Les scores sont envoyés après le backtest :

```python
from langfuse import get_client

langfuse = get_client()
langfuse.create_score(trace_id=trace_id, name="backtest_wape", value=0.18)
langfuse.create_score(trace_id=trace_id, name="q90_coverage", value=0.91)
```

## Mise en place

1. Créer un projet sur https://cloud.langfuse.com et générer les clés API.
2. Dans `.env` : `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`.
3. Installer le SDK Python : `pip install langfuse`.
4. Avant d'instrumenter, lire https://langfuse.com/docs/observability/best-practices.md et vérifier les paramètres dans la référence API (https://api.reference.langfuse.com/index.md) plutôt que de les deviner.
5. **Livrable du 16:00** : le lien du projet Langfuse est à soumettre avec le repo et la vidéo.
