import { defineRailway, github, project, service } from "railway/iac";
// This repository manages only its own resources in the environment. Other
// repositories export their own partial name.
// See https://docs.railway.com/infrastructure-as-code#multi-repo-projects
export const partial = "mydoc-gateway";
export default defineRailway(() => {
  const mydocGateway = service("mydoc-gateway", {
    source: github("Jekibakai/MedTech", { branch: "main", checkSuites: false, rootDirectory: "." }),
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "Dockerfile", watchPatterns: ["Dockerfile", ".dockerignore", "pyproject.toml", "uv.lock", "main.py", "app/**", "web/**", "mobile/**", "docs/api/openapi.yaml", ".railway/**"] },
    start: "/bin/sh -c \"exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log --proxy-headers '--forwarded-allow-ips=*'\"",
    healthcheck: "/health",
    healthcheckTimeout: 120,
    replicas: { "us-east4-eqdc4a": 1 },
  });

  return project("gleaming-illumination", {
    variables: { managed: false },
    resources: [mydocGateway],
  });
});
