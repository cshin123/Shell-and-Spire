# The Real Forge Trials

The Forge Isles taught you to ship with a simulated `git` and `docker`. These two trials are the real
thing. You do them on your own machine, with real tools, outside the game. When you're done, go back to
Forgemaster Hale in Port Tallow and choose **Check my work**: the game runs real checks against this folder.

You need:

- **Docker Desktop**, running.
- **git**.
- A **GitHub account** (free) for the second trial.

You may look things up: the docs are part of the craft. Try first without them.

---

## Trial 1: The Crate Trial (a real container)

Package Tallow Scales as an image, run it, and push it to a registry.

1. Write a `Dockerfile` in this folder. The checks want:
   - a base image **pinned to a version** (not `latest`, and not a bare name);
   - an image **under 250 MB** (hint: there are `-slim` Python images);
   - the app running as a **user other than root**;
   - **no `.env` and no `.git`** inside the image (hint: `.dockerignore`);
   - a **`HEALTHCHECK`** that really calls `/health`. The slim images have no `curl`, but they do have
     Python;
   - the app answering on the port it listens on (8000, or whatever you set `PORT` to).
2. Build it and try it:

       docker build -t tallow-scales:1.0.0 .
       docker run --rm -p 8000:8000 tallow-scales:1.0.0
       (in another terminal)  curl http://localhost:8000/weigh?grams=1500

3. Push it to a registry. Use a **local registry**, so you don't need an account:

       docker run -d -p 5000:5000 --name registry registry:2
       docker tag tallow-scales:1.0.0 localhost:5000/tallow-scales:1.0.0
       docker push localhost:5000/tallow-scales:1.0.0

   The checks want a **version tag** (like `1.0.0`) on `localhost:5000/tallow-scales`, not just `latest`.
   If port 5000 is taken on your machine, use 5001 for the registry instead.

The checker builds its own copy of your image (tagged `tallow-scales:trial`), runs it on a random port,
calls `/health` and `/weigh`, runs your HEALTHCHECK inside it, and then removes the container.

---

## Trial 2: The Conveyor Trial (a real GitHub Actions workflow)

Put Tallow Scales on GitHub with a CI workflow that guards `main`.

1. Write `.github/workflows/ci.yml`. The checks want a workflow that:
   - runs on **pushes to `main`** and on **pull requests into `main`**;
   - checks out the code and **sets up Python** (with the official actions, each **pinned to a version**);
   - **runs the tests** (`python -m unittest -v`);
   - **builds the Docker image**, but **only after the tests pass** (a later step in the same job, or a
     job that `needs:` the test job);
   - holds **no secrets in plain text**.
2. Make this folder a git repository and keep `.env` out of it (hint: `.gitignore`). Commit, create an
   empty repository on GitHub (public is simplest), and push `main` to it.
3. Watch the run in the repository's **Actions** tab until it's green.
4. **See the gate work:** break a test on purpose (change an expected value), commit and push, and watch
   the run go red. Then fix it, push again, and watch it go green.

The checker reads your workflow, runs `git` in this folder, and asks the GitHub API about the runs for
your latest commit. A public repository needs nothing more. For a **private** repository, set the
environment variable `GITHUB_TOKEN` to a token that can read Actions before you start the game; the game
only sends it to api.github.com.

---

## Trial 3: The Hive Trial (a real Kubernetes cluster)

Run Tallow Scales on a real, local Kubernetes cluster, then put it through a bad day. This one opens once
you've passed the Hive Gate.

You need a **local cluster**: any one of **kind** (`kind create cluster`), **minikube** (`minikube start`), or
**Docker Desktop** with Kubernetes turned on. The checker refuses any context that doesn't look local, so it
can never poke at a real one. And you need the image from the Crate Trial.

1. Give the cluster your image. Docker Desktop's Kubernetes can already see it. For kind:
   `kind load docker-image tallow-scales:1.0.0`. For minikube: `minikube image load tallow-scales:1.0.0`.
2. Write your manifests in a `k8s` folder here (`k8s/deployment.yaml`, `k8s/service.yaml`) and apply them
   with `kubectl apply -f k8s/`. The checks want:
   - a **Deployment called `tallow-scales`** with **at least 2 ready replicas**;
   - an image **pinned to a version** (and `imagePullPolicy: IfNotPresent`, so a loaded image is used);
   - a **readiness probe** and a **liveness probe** on `/health`, and a **memory limit**;
   - a **Service** whose selector matches the pods, so it has endpoints. Try it:
     `kubectl port-forward svc/tallow-scales 8080:80`, then `curl http://localhost:8080/health`.
3. **Break a probe:** point the liveness probe at a path that doesn't exist (`/nope`), apply, and watch the
   restarts climb with `kubectl get pods -w`. Then put it back and apply again.
4. **Roll out a new version:** tag the image as `1.0.1` (rebuild it, or just `docker tag`), load it into the
   cluster, and `kubectl set image deployment/tallow-scales tallow-scales=tallow-scales:1.0.1`. Watch it with
   `kubectl rollout status`.
5. **Roll it back:** `kubectl rollout undo deployment/tallow-scales`, and look at
   `kubectl rollout history deployment/tallow-scales`.

The checker only reads (`kubectl get ... -o json`): it never changes anything in your cluster. It looks for
your deployment in any namespace, its service and endpoints, its ReplicaSets (each revision keeps one, which is
how it can see the probe you broke and the rollback you made), and its pods' restart counts.

Good luck, Forgewright.
