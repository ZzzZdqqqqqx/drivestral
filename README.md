# Drivestral

Projet du hackathon **Ahead of Time** (Mistral × ClickHouse × Langfuse), Paris, 5 décembre 2026, track **Open (mobilité)**.

**Sujet :** prévoir la demande Uber horaire sur les 262 zones de New York et recommander où pré-positionner les chauffeurs avant les pics.

> Prévoir la demande Uber par zone avec **Timestral**, puis faire décider à des agents orchestrés par **Mistral Large 4** l'action qu'un opérateur prendrait, avec données et prévisions dans **ClickHouse** et chaque run tracé dans **Langfuse**.

## Structure

```
docs/hackathon/   Brief officiel de l'événement (slides)
docs/plan.md      Plan de travail détaillé (architecture, backtest, schéma ClickHouse)
docs/langfuse.md  Traçabilité et évaluation avec Langfuse
CLAUDE.md         Contexte projet, règles et barème
```

## Construit pendant l'événement

Tout le code de ce dépôt a été écrit le 5 décembre 2026 pendant le hackathon.
