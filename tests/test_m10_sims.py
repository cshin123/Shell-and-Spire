"""The M10 simulators: kubectl, Terraform, the k8s/terraform/iam config checks and incident dashboards."""
from game.learning import incidents
from game.learning.configcheck import ConfigProblem, policy_allows
from game.learning.shell import build_fs, check_state

DEPLOY = """apiVersion: apps/v1
kind: Deployment
metadata: {name: scales}
spec:
  replicas: 3
  selector: {matchLabels: {app: scales}}
  template:
    metadata: {labels: {app: scales}}
    spec:
      containers:
        - name: scales
          image: tallow/scales:1.0
          ports: [{containerPort: 8000}]
          readinessProbe: {httpGet: {path: /health, port: 8000}}
---
apiVersion: v1
kind: Service
metadata: {name: scales}
spec:
  selector: {app: scales}
  ports: [{port: 80, targetPort: 8000}]
"""


def kube_fs():
    return build_fs({"files": {"/home/hero/deploy.yaml": DEPLOY}, "k8s": {}})


def run(fs, cmd):
    return fs.run(cmd)[0]


def test_kubectl_apply_and_serve():
    fs = kube_fs()
    assert "deployment.apps/scales created" in run(fs, "kubectl apply -f deploy.yaml")
    out = run(fs, "kubectl get pods")
    assert out.count("Running") == 3
    ok, why = check_state(fs, {"k8s": {"deployment": {"name": "scales", "ready": 3},
                                       "service": {"name": "scales", "endpoints": 3}}}, "")
    assert ok, why


def test_bad_rollout_stalls_and_undo_recovers():
    fs = kube_fs()
    run(fs, "kubectl apply -f deploy.yaml")
    run(fs, "kubectl set image deployment/scales scales=tallow/scales:1.2")
    pods = run(fs, "kubectl get pods")
    assert "CrashLoopBackOff" in pods and pods.count("Running") >= 2   # old pods keep serving
    assert "Traceback" in run(fs, "kubectl logs deploy/scales") or "Error" in run(fs, "kubectl logs deploy/scales")
    run(fs, "kubectl rollout undo deployment/scales")
    ok, why = check_state(fs, {"k8s": {"deployment": {"name": "scales", "ready": 3, "image": "tallow/scales:1.0"},
                                       "no_crashloop": True}}, "")
    assert ok, why


def test_missing_image_is_imagepullbackoff():
    fs = kube_fs()
    run(fs, "kubectl apply -f deploy.yaml")
    run(fs, "kubectl set image deployment/scales scales=tallow/scales:9.9")
    assert "ImagePullBackOff" in run(fs, "kubectl get pods")


MAIN_TF = '''
variable "env" {
  type    = string
  default = "staging"
}
resource "isles_server" "web" {
  count = 2
  name  = "web-${count.index}"
  size  = "small"
  image = "tallow-os-2"
}
resource "isles_db" "main" {
  name     = "ledger"
  engine   = "pg16"
  size     = "small"
  password = "x"
  lifecycle {
    prevent_destroy = true
  }
}
output "ips" {
  value = isles_server.web[*].ip
}
'''


def tf_fs(**extra):
    return build_fs({"files": {"/home/hero/infra/main.tf": MAIN_TF}, "cwd": "/home/hero/infra",
                     "tf": {"dir": "/home/hero/infra", **extra}})


def test_terraform_needs_init_then_plans_and_applies():
    fs = build_fs({"files": {"/home/hero/infra/main.tf": MAIN_TF}, "cwd": "/home/hero/infra"})
    assert "terraform init" in run(fs, "terraform plan")
    run(fs, "terraform init")
    assert "Plan: 3 to add, 0 to change, 0 to destroy." in run(fs, "terraform plan")
    assert "Apply cancelled" in run(fs, "terraform apply")
    out = run(fs, "terraform apply -auto-approve")
    assert "Apply complete! Resources: 3 added" in out and "ips = [" in out
    assert "No changes." in run(fs, "terraform plan")


def test_drift_replacement_and_prevent_destroy():
    fs = tf_fs(apply=True)
    run(fs, "isles server set web-0 size=large")
    out = run(fs, "terraform plan")
    assert "changed outside of Terraform" in out and "1 to change" in out
    run(fs, "sed -i 's/tallow-os-2/tallow-os-3/' main.tf")
    out = run(fs, "terraform plan")
    assert "# forces replacement" in out and "2 to add, 0 to change, 2 to destroy" in out
    run(fs, "sed -i 's/pg16/pg15/' main.tf")
    assert "Instance cannot be destroyed" in run(fs, "terraform plan")


def test_saved_plan_goes_stale_and_lock():
    fs = tf_fs(apply=True)
    run(fs, "sed -i 's/small\"\\n  image/medium\"\\n  image/' main.tf")
    run(fs, "terraform plan -out=tfplan")
    run(fs, "isles server set web-1 size=xlarge")
    run(fs, "terraform state rm isles_server.web[1]")
    assert "stale" in run(fs, "terraform apply tfplan")
    fs = tf_fs(apply=True, lock="odo")
    assert "state lock" in run(fs, "terraform plan")
    run(fs, "terraform force-unlock 8f2c-41d7")
    ok, why = check_state(fs, {"tf": {"unlocked": True, "clean": True, "state": ["isles_db.main"]}}, "")
    assert ok, why


def test_import_a_hand_made_bucket():
    fs = tf_fs(apply=True, cloud={"isles_bucket": {"old-logs": {}}})
    run(fs, "printf 'resource \"isles_bucket\" \"logs\" {\\n  name = \"old-logs\"\\n}\\n' > buckets.tf")
    bid = run(fs, "isles bucket list").split()[0]
    assert "Import successful" in run(fs, f"terraform import isles_bucket.logs {bid}")
    ok, why = check_state(fs, {"tf": {"clean": True, "state": ["isles_bucket.logs"]}}, "")
    assert ok, why


def test_config_kinds():
    k = ConfigProblem("k", "k8s", "d.yaml", "", "", [{"rule": "ready", "deployment": "scales"},
                                                     {"rule": "endpoints", "service": "scales", "min": 3}], {})
    assert k.judge(DEPLOY).passed
    assert not k.judge(DEPLOY.replace("selector: {app: scales}\n  ports", "selector: {app: scale}\n  ports")).passed
    old = 'resource "isles_db" "main" {\n  name = "ledger"\n  engine = "pg15"\n  size = "small"\n  password = var.pw\n}\n' \
          'variable "pw" {\n  type = string\n  sensitive = true\n}\n'
    t = ConfigProblem("t", "terraform", "main.tf", "", "", [{"rule": "no_replace", "address": "isles_db.main"},
                                                            {"rule": "plan", "change": 1}], {"applied": old, "vars": {"pw": "p"}})
    assert t.judge(old.replace('"small"', '"medium"')).passed
    assert not t.judge(old.replace('"pg15"', '"pg16"')).passed
    pol = {"Statement": [{"Effect": "Allow", "Action": "s3:Get*", "Resource": "arn:aws:s3:::logs/*"},
                         {"Effect": "Deny", "Action": "s3:GetObject", "Resource": "arn:aws:s3:::logs/secret/*"}]}
    assert policy_allows(pol, "s3:GetObject", "arn:aws:s3:::logs/a.txt")
    assert not policy_allows(pol, "s3:GetObject", "arn:aws:s3:::logs/secret/k")
    assert not policy_allows(pol, "s3:PutObject", "arn:aws:s3:::logs/a.txt")


def test_dashboard_series():
    dash = {"start": "13:50", "series": [{"name": "5xx", "values": {"n": 20, "base": 1, "at": {12: 8}}},
                                         {"name": "p99", "values": [1] * 20}], "events": [{"at": 12, "text": "deploy"}]}
    assert incidents.problems(dash) == []
    s = incidents.series(dash)[0][1]
    assert len(s) == 20 and min(s[12:]) > 5 > max(s[:12])
    assert incidents.clock("23:55", 10) == "00:05"
    assert incidents.problems({"series": [{"name": "a", "values": [1, 2]}, {"name": "b", "values": [1]}]})
