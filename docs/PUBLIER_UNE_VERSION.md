# Publier une version téléchargeable (pour le mainteneur)

Une fois ce dépôt poussé sur GitHub, la publication est automatique grâce à
`.github/workflows/release.yml` : GitHub construit les applications Windows, macOS et Linux et les
met sur la page **Releases**.

## Étapes

1. Poussez le code sur GitHub (branche `main`). Le workflow lance les tests sur les 3 systèmes
   (onglet **Actions**). Corrigez si un test échoue.
2. Créez une étiquette de version et poussez-la :

   ```bash
   git tag v2.0.0
   git push origin v2.0.0
   ```

3. Attendez ~10 minutes (onglet **Actions**). Une *Release* « v2.0.0 » apparaît avec trois fichiers :
   `WebNovelTranslator-windows.zip`, `-macos.zip`, `-linux.tar.gz`.
4. Donnez simplement le lien de la page Releases aux utilisateurs
   (voir [GUIDE_UTILISATEUR.md](GUIDE_UTILISATEUR.md)).

Pour une nouvelle version : changez `version` dans `pyproject.toml` et `__version__` dans
`src/webnovtrans/__init__.py`, puis recommencez avec `v2.0.1`, etc.

## Construire en local (Windows)

```bash
pip install -e ".[app]" pyinstaller
python packaging/build.py        # -> dist/WebNovelTranslator.exe
```

## Limites connues

* Les applications ne sont **pas signées** : Windows (SmartScreen) et macOS (Gatekeeper) affichent un
  avertissement au premier lancement. Les signer demande un certificat payant.
* Seul le build Windows a été testé par l'auteur ; macOS et Linux sont construits par le workflow mais
  n'ont pas été exécutés.
