# RSRF: regional and surge-guided residual forecasting

AirSwap · Inha University · Machine Learning Project · 2026

RSRF is the B3 variant of the controlled seasonal comparison. It combines regional residual forecasting with state-conditioned residual selection and surge-probability correction. The reference experiment uses a 30-tree random forest; it is not the earlier 200-tree GP-BO deployment model.

## Repository layout

- `docs/`: static project site (Home, Method, Results, Code), actual experiment charts and local reproduction downloads.
- `rsrf/`: unchanged seasonal-comparison implementation, configuration, tests, reference metrics and execution logs. `requirements.txt` is added for installation.
- `rsrf/results/seasonal_metrics.json`: full reference results and protocol.

The original prepared dataset, fitted `models.joblib`, credentials and private team materials are deliberately excluded. Obtain permission before publicly sharing the code or any dataset. Choose a license with the team; no license is assumed here.

## Preview locally

Open `docs/index.html` in a recent Chrome, Edge, Firefox or Safari browser. Keep the folder structure intact. No Node.js, external CDN, build process or backend is required. Equations use native MathML. Alternatively:

```powershell
python -m http.server 8000 --directory docs
```

Visit `http://localhost:8000/`.

## Publish with GitHub Pages

1. Create a **new empty public repository**, e.g. `RSRF`, at https://github.com/new. Do not initialize with a README or .gitignore. The owner name and repository name are examples, not an existing repository.
2. Extract the complete release package and open PowerShell inside the folder containing this README. Before publication, confirm team approval, actual author names and affiliation, and code/data sharing rights. Check `.gitignore` and `git status` before committing.
3. Optional: edit `docs/data/project.js`. Set `authors` to the confirmed author names. For local previews, custom domains, organization sites with nonstandard paths, or a different source repository, set `githubUrl` to the exact `https://github.com/OWNER/REPOSITORY` address, and `githubBranch` to the actual source branch. If left blank, standard `https://OWNER.github.io/REPOSITORY/` hosting automatically connects to its repository. The Code page links directly to the corresponding source files. No nonexistent repository links appear in local preview.
4. Upload the *whole root contents*, including `docs/`, `rsrf/`, `.gitignore`, and README, to `main`. Do not upload just `docs/`, and do not add the historical `.github/workflows/pages.yml` from the previous site. This version uses branch deployment, not a custom workflow.

```powershell
git init
git add .
git status
git commit -m "Publish RSRF research project"
git branch -M main
# Replace the example with your new repository's exact URL.
git remote add origin https://github.com/OWNER/RSRF.git
git push -u origin main
```

5. On GitHub, open the repository's **Settings → Pages → Build and deployment**. Choose **Deploy from a branch**, branch `main`, folder `/docs`, and **Save**. Check the deployment in Actions/Pages. The actual URL is provided by GitHub; the expected URL for a standard project repository is `https://OWNER.github.io/RSRF/`.
6. On the published site, open Code and click the repository and file links. They should point to `github.com/OWNER/RSRF` and `github.com/OWNER/RSRF/blob/main/rsrf/...`.

If the repository already contains commits, clone it and copy this package into a separate clean working tree or coordinate with the team instead of force-pushing. Remove the previous custom Pages workflow if it would conflict with branch deployment. No live GitHub repository has been created or changed by this package.

Official Pages instructions: https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site

## Reproduce the reference comparison

Use Python 3.12 and the exact team-provided prepared dataset ZIP. See `rsrf/README.md` for protocol and limitations. From the repository root:

```powershell
cd rsrf
python -m pip install -r requirements.txt
python -m unittest -v test_factorial.py test_seasonal.py
python run_seasonal.py --data "C:\path\to\incheon_prepared.zip" --out seasonal_results --jobs 4
```

The dataset is not bundled. Compare the input SHA-256 and software versions with `rsrf/results/seasonal_metrics.json`. Results remain exploratory because 2025 was inspected during earlier work. See `rsrf/README.md` for all conditions and limitations. No model retraining is needed to display the website.
