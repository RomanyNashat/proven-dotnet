---
name: cicd-github-actions
description: GitHub Actions for .NET: build/test/publish pipelines, caching, matrix builds, secrets, container publishing. The workflows shown pass actionlint (with shellcheck) and zizmor in CI.
version: 1.3.0
---

# GitHub Actions CI/CD Patterns

Every workflow below is a file in `tests/Workflows/` that CI checks with actionlint, including shellcheck
on the `run:` scripts, and with zizmor for the workflow's own security. That proves they're valid
workflows with sound shell. Tests in the same folder read them as YAML and check what they decide: which
runs reach production, which image tag gets deployed, what each job may do, that every action is pinned
and no script takes an expression. Nothing here runs against a real registry or cluster.

## The four habits every workflow here keeps

- **Actions by commit SHA**, with the version in a comment: `actions/checkout@<40 hex> # v7.0.1`. A tag
  can be moved to other code, which is how a compromised action reached thousands of repos' secrets in
  2025. Dependabot (`package-ecosystem: github-actions`, with a `cooldown`) keeps the SHAs current.
- **`persist-credentials: false`** on checkout, unless the job pushes with git: otherwise the token stays
  in the workspace for every later step and artifact.
- **`permissions: contents: read`** at the top, and each job asks for what it uses (`packages: write` to
  push an image, `id-token: write` for OIDC).
- **No `${{ }}` inside `run:`**: an expression is pasted into the script before the shell sees it, so a
  branch name or a title with a quote or `$( )` runs as code. Pass it through `env:` and use `"$NAME"`.

## PR Validation Pipeline

<!-- sample: tests/Workflows/pr-validation.yml -->
```yaml
name: PR Validation

on:
  pull_request:
    branches: [main, develop]
    paths-ignore:
      - '**/*.md'
      - '.github/ISSUE_TEMPLATE/**'

concurrency:
  group: pr-${{ github.event.pull_request.number }}
  cancel-in-progress: true

# Read only unless a job says otherwise.
permissions:
  contents: read

jobs:
  build-and-test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_DB: testdb
          POSTGRES_USER: test
          POSTGRES_PASSWORD: test
        ports:
          - 5432:5432
        options: >-
          --health-cmd pg_isready
          --health-interval 5s
          --health-timeout 3s
          --health-retries 5
      redis:
        image: redis:7-alpine
        ports:
          - 6379:6379

    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - name: Setup .NET
        uses: actions/setup-dotnet@0f4a354dd5547a28c70b7853dbd95d5b67886e73 # v6.1.0
        with:
          dotnet-version: '10.0.x'

      - name: Cache NuGet packages
        uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0
        with:
          path: ~/.nuget/packages
          key: nuget-${{ runner.os }}-${{ hashFiles('**/*.csproj', '**/Directory.Packages.props') }}
          restore-keys: nuget-${{ runner.os }}-

      - name: Restore
        run: dotnet restore

      - name: Build
        run: dotnet build --no-restore -warnaserror

      - name: Unit Tests
        run: |
          dotnet test --no-build \
            --filter "Category!=Integration&Category!=Production" \
            --logger "trx;LogFileName=unit-tests.trx" \
            /p:CollectCoverage=true \
            /p:CoverletOutputFormat=cobertura \
            /p:CoverletOutput=./coverage/ \
            /p:Threshold=80 \
            /p:ThresholdType=line

      # The runner has ICU and time zone data; the production image may not. Tests marked Production run
      # again without them, in UTC, and each checks those conditions before it starts.
      - name: Production-condition Tests
        env:
          DOTNET_SYSTEM_GLOBALIZATION_INVARIANT: '1'
          TZDIR: /nonexistent-tzdata
          TZ: UTC
        run: dotnet test --no-build --filter "Category=Production"

      - name: Architecture Tests
        run: dotnet test --no-build --filter "Category=Architecture"

      - name: Integration Tests
        env:
          ConnectionStrings__PostgreSQL: "Host=localhost;Database=testdb;Username=test;Password=test"
          Redis__ConnectionString: "localhost:6379"
        run: |
          dotnet test --no-build \
            --filter "Category=Integration" \
            --logger "trx;LogFileName=integration-tests.trx"

      - name: NuGet Vulnerability Check
        run: |
          if dotnet list package --vulnerable --include-transitive 2>&1 | tee /dev/stderr | grep -q "has the following vulnerable"; then
            echo "::error::A package has a known vulnerability."
            exit 1
          fi

      - name: Upload Coverage
        if: always()
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: coverage-report
          path: '**/coverage/*.cobertura.xml'

      - name: Upload Test Results
        if: always()
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: test-results
          path: '**/*.trx'
```

Production-condition tests: the runner has ICU and time zone data, and a slim production image may not.
Tests marked `Production` run in their own step without them, in UTC, and are left out of the ordinary
run, where they'd fail by design (tested: the step recreates exactly the conditions our own CI uses).

## Deploy Pipeline

<!-- sample: tests/Workflows/deploy.yml -->
```yaml
name: Deploy

on:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      environment:
        description: 'Target environment'
        required: true
        type: choice
        options: [staging, production]

# Nothing by default; each job asks for what it uses.
permissions:
  contents: read

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository }}/order-service

jobs:
  build-and-push:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write   # push the image
    outputs:
      # The commit, never the branch tag: `main` is the same string on every push, so `kubectl set image`
      # would see no change and nothing would roll out.
      image-tag: ${{ github.sha }}

    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - name: Docker meta
        id: meta
        uses: docker/metadata-action@dc802804100637a589fabce1cb79ff13a1411302 # v6.2.0
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=sha,prefix=,format=long
            type=ref,event=branch
            type=semver,pattern={{version}}

      - name: Login to GHCR
        uses: docker/login-action@8aa5831fb8d48d8f76594c7ddde61ae58019f550 # v4.8.0
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069 # v4.4.1
      - name: Build and push
        uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
        with:
          context: .
          file: src/OrderService.Api/Dockerfile
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
          platforms: linux/amd64

  deploy-staging:
    needs: build-and-push
    runs-on: ubuntu-latest
    environment: staging
    permissions:
      contents: read
      id-token: write   # OIDC token for Azure

    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - name: Azure Login (OIDC)
        uses: azure/login@a641126d1b8aa4d1fa005f4f92df94a3a4c4c906 # v3.1.0
        with:
          client-id: ${{ secrets.AZURE_CLIENT_ID }}
          tenant-id: ${{ secrets.AZURE_TENANT_ID }}
          subscription-id: ${{ secrets.AZURE_SUBSCRIPTION_ID }}

      - name: Set AKS context
        uses: azure/aks-set-context@883bdc8d8d1d0fd87e66cc4ba6f0b618f9eb5281 # v5.0.1
        with:
          resource-group: ${{ secrets.AKS_RESOURCE_GROUP }}
          cluster-name: ${{ secrets.AKS_CLUSTER_NAME }}

      - name: Deploy to AKS
        env:
          # Expressions go into the shell through env, never pasted into the script: a value with a quote or a
          # $( ) in it would run as code.
          IMAGE: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}:${{ needs.build-and-push.outputs.image-tag }}
        run: |
          kubectl set image deployment/order-service \
            order-service="$IMAGE" \
            -n order-service
          kubectl rollout status deployment/order-service \
            -n order-service --timeout=300s

  deploy-production:
    needs: [build-and-push, deploy-staging]
    # Only a manual run that chose production. A push to main stops at staging, and a manual run that
    # chose staging stays there even when it runs from main.
    if: github.event_name == 'workflow_dispatch' && inputs.environment == 'production'
    runs-on: ubuntu-latest
    environment:
      name: production   # required reviewers on this environment are the approval
      url: https://api.example.com
    permissions:
      contents: read
      id-token: write

    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - name: Azure Login (OIDC)
        uses: azure/login@a641126d1b8aa4d1fa005f4f92df94a3a4c4c906 # v3.1.0
        with:
          client-id: ${{ secrets.AZURE_CLIENT_ID_PROD }}
          tenant-id: ${{ secrets.AZURE_TENANT_ID }}
          subscription-id: ${{ secrets.AZURE_SUBSCRIPTION_ID_PROD }}

      - name: Set AKS context
        uses: azure/aks-set-context@883bdc8d8d1d0fd87e66cc4ba6f0b618f9eb5281 # v5.0.1
        with:
          resource-group: ${{ secrets.AKS_RESOURCE_GROUP_PROD }}
          cluster-name: ${{ secrets.AKS_CLUSTER_NAME_PROD }}

      - name: Deploy with canary
        env:
          # Expressions go into the shell through env, never pasted into the script: a value with a quote or a
          # $( ) in it would run as code.
          IMAGE: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}:${{ needs.build-and-push.outputs.image-tag }}
        run: |
          # Update canary deployment first (10% traffic)
          kubectl set image deployment/order-service-canary \
            order-service="$IMAGE" \
            -n order-service
          kubectl rollout status deployment/order-service-canary -n order-service --timeout=300s

          # A wait is not a check: promote only if the canary's error rate held. Replace this with a query
          # against your monitoring that exits non-zero when it didn't.
          echo "Watching the canary for 5 minutes..."
          sleep 300

          # Promote to full deployment
          kubectl set image deployment/order-service \
            order-service="$IMAGE" \
            -n order-service
          kubectl rollout status deployment/order-service -n order-service --timeout=300s
```

What the deploy decides (the first three are tested against the file):
- **Production runs only from a manual run that chose it.** A push to `main` stops at staging. The
  condition this replaced, `inputs.environment == 'production' || github.ref == 'refs/heads/main'`, sent
  a manual run that chose *staging* to production too, whenever it ran from `main` (a story test). The
  `production` environment's required reviewers are the approval.
- **The deployed tag is the commit.** `docker/metadata-action`'s `version` output is the highest-priority
  tag, which on a push is the branch name. `main` is the same string every time, so `kubectl set image`
  sees no change and nothing rolls out.
- **Each job asks for its own permissions.** The workflow default is `contents: read`; only the build
  can push packages, and only the deploy jobs get an OIDC token.
- **A wait is not a check.** `sleep 300` only waits. Promote the canary after a query against your
  monitoring that fails when the error rate went up.

## Reusable Workflow (shared across services)

<!-- sample: tests/Workflows/reusable-build.yml -->
```yaml
# .github/workflows/dotnet-service.yml (reusable)
name: .NET Service CI

on:
  workflow_call:
    inputs:
      service-name:
        required: true
        type: string
      dockerfile-path:
        required: true
        type: string
      dotnet-version:
        required: false
        type: string
        default: '10.0.x'

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-dotnet@0f4a354dd5547a28c70b7853dbd95d5b67886e73 # v6.1.0
        with:
          dotnet-version: ${{ inputs.dotnet-version }}
      - run: dotnet build -warnaserror
      - run: dotnet test --filter "Category!=Integration"
```

The calling workflow in each service:

<!-- sample: tests/Workflows/reusable-build-caller.yml -->
```yaml
# .github/workflows/ci.yml (in the service)
name: Order Service CI
on: [push, pull_request]
permissions:
  contents: read   # the called workflow gets no more than its caller allows
jobs:
  ci:
    uses: ./.github/workflows/dotnet-service.yml # zizmor: ignore[self-repository]
    with:
      service-name: order-service
      dockerfile-path: src/OrderService.Api/Dockerfile
```
