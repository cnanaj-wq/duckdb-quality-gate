# Contribuer

Les corrections et les idées sont les bienvenues. *Corrections and ideas are welcome, in English or French.*

## Signaler une anomalie ou proposer une idée

Ouvre une issue avec le modèle proposé. Indique ce que tu as lancé, ce que tu attendais et ce que tu as obtenu.

## Proposer une modification

1. Crée une branche à partir de `main`.
2. Lance les contrôles avant de pousser (aucun PostgreSQL n'est nécessaire pour les tests) :

   ```powershell
   python -m pip install -r requirements.txt ruff
   ruff check .
   ruff format --check .
   python -m pytest -q
   ```

3. Ouvre une pull request qui explique le pourquoi du changement.

## Règles

- Aucune donnée personnelle, aucun secret : le mot de passe local reste dans `.env`, qui n'est pas suivi par git.
- Les fichiers générés (`data/landing/`, `warehouse/`, `*.duckdb`) ne sont pas versionnés : ils se recréent avec les scripts.
- Tout chiffre ajouté à la documentation doit pouvoir être recalculé par une commande du dépôt et se retrouver dans `results/`.
