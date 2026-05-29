# DEPLOY — Push to GitHub in one paste

This file gives you the exact commands to publish the repository as
`interactive-financial-survival-engine` and pin it to your profile.

The work has been built in a scratch folder I can write to. **Step 1** is for you to move it to your Desktop with the proper name.

---

## 0. Prerequisites (one-time)

```powershell
# install GitHub CLI if you don't have it
winget install --id GitHub.cli
gh auth login   # follow the browser prompt
```

You can skip `gh` and use the GitHub website to create the repo — instructions for that route are at the bottom.

---

## 1. Move the project to your Desktop

The build lives in this session's `outputs/` folder. Open File Explorer at:

```
%APPDATA%\Claude\local-agent-mode-sessions\<session-id>\...\outputs\Project_Alpha_Financial_Simulation_Engine
```

Drag the `Project_Alpha_Financial_Simulation_Engine` folder onto your Desktop. The path should end up as:

```
C:\Users\amogh\Desktop\Project_Alpha_Financial_Simulation_Engine
```

---

## 2. Smoke-test locally (Windows)

```powershell
cd C:\Users\amogh\Desktop\Project_Alpha_Financial_Simulation_Engine
.\run.bat
```

That builds a `.venv`, installs Streamlit / pandas / plotly, and opens the dashboard at `http://localhost:8501`. Confirm the sidebar, the cash chart, and the End Quarter button all work, then `Ctrl+C` to stop.

---

## 3. Initialise git and push to GitHub (the one-paste sequence)

Open PowerShell at the project root and run:

```powershell
cd C:\Users\amogh\Desktop\Project_Alpha_Financial_Simulation_Engine

git init
git branch -M main
git add .
git commit -m "production: deploy standalone gamified financial risk simulation engine"

# create the GitHub repo and push in one shot
gh repo create interactive-financial-survival-engine --public --source=. --remote=origin --push
```

When that finishes, open the URL it prints — you should see the README rendered with the ASCII architecture diagram and the maths section.

---

## 4. Pin it to your profile

```powershell
# the gh CLI doesn't expose pinning yet; do it in the browser:
start https://github.com/<your-handle>
```

On your profile page → **Customize your pins** → tick `interactive-financial-survival-engine` → Save.

---

## 5. (Optional) Free public deployment

```powershell
# Streamlit Community Cloud will host the live demo for free
start https://share.streamlit.io/deploy
```

Point it at:
- Repo: `<your-handle>/interactive-financial-survival-engine`
- Branch: `main`
- Main file: `ui_layer/app.py`

Hit **Deploy**. Two minutes later you have a public URL you can paste straight onto your CV — something like `https://atlas-engine.streamlit.app`.

---

## If you do not have / want to install `gh`

After `git init` / `git add .` / `git commit ...`:

1. Open https://github.com/new in your browser, name the repo `interactive-financial-survival-engine`, set it to **Public**, do **not** initialise with a README, click Create.
2. Copy the HTTPS remote URL.
3. Then:

```powershell
git remote add origin https://github.com/<your-handle>/interactive-financial-survival-engine.git
git push -u origin main
```

---

## Sanity checklist before you share the link in an application

- [ ] `README.md` renders cleanly on the repo home page
- [ ] `requirements.txt` is at the root (so Streamlit Cloud picks it up)
- [ ] `ui_layer/app.py` runs without traceback on a fresh `pip install`
- [ ] All `data_matrices/*.json` are committed (engine fails without them)
- [ ] No `__pycache__/` folders got committed (the `.gitignore` should handle this)

Once those are ticked, drop the GitHub link on your portfolio site (`amogh-h-h-portfolio.vercel.app`) and in the projects section of your CV.
