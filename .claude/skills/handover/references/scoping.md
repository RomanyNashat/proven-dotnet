# handover: service scoping

Part of the `handover` skill, kept here so the skill itself stays whole after a compact.

## 1.5 Service Scoping Logic

When the developer chooses **scoped mode**, the handover focuses on specific services
rather than everything. This section defines how scoping works.

### 1.5.1 Service Discovery from Source Paths

The developer provides one or more source paths. For each path, list subdirectories:

```bash
# List all immediate subdirectories (each is a service/project)
ls -d <source_path>/*/ 2>/dev/null | xargs -n1 basename
```

Example: given path `C:\Projects\Shop\Source`, this might return:
```
OrderService
CatalogService
BasketApi
PaymentService
SharedLibraries
AuthService
ApiGateway
```

Present these as a multi-select list. The developer picks which services to include.

If the developer provides multiple source paths, accumulate all selections into a
single unified service list. Deduplicate by name (case-insensitive).

### 1.5.2 Branch-to-Service Matching

When filtering git branches to selected services, a branch matches if ANY of these are true:

1. **Branch name contains service name** (case-insensitive, with common variations):
   - `feature/SHOP-123-order-retry` matches "OrderService"
   - Match against: full name, kebab-case, shortened forms (e.g., "order" matches "OrderService")

2. **Changed files are under that service's directory**:
   ```bash
   git diff --name-only "$DEFAULT_BRANCH".."$BRANCH" | grep -i "<service-name-or-directory>"
   ```

3. **Commit messages reference the service**:
   ```bash
   git log "$DEFAULT_BRANCH".."$BRANCH" --oneline | grep -i "<service-name>"
   ```

If a branch matches multiple selected services, include it once and note all related services.

If a branch matches NO selected services, exclude it from the scoped handover.

### 1.5.3 ADR Scoping

In scoped mode, only scan ADR directories matching selected services:

```bash
# Instead of scanning all ADR directories:
#   find docs/decisions -name "*.md" -type f
# Only scan selected service directories:
for SERVICE in "${SELECTED_SERVICES[@]}"; do
  find docs/decisions -name "*.md" -type f 2>/dev/null | grep -i "$SERVICE"
done
```

### 1.5.4 Section Scoping Rules

Not all 17 sections are scoped. Some are inherently about the developer (not services).

| Section | Scoped? | Behavior in Scoped Mode |
|---------|---------|------------------------|
| 1. General Info | No | Always full — it's about you, not services |
| 2. Distribution Matrix | **Yes** | Only list selected services |
| 3. Active Tickets | **Yes** | Only branches matching selected services |
| 4. Services Owned | **Yes** | Only selected services |
| 5. Scheduled Jobs | **Yes** | Only jobs related to selected services |
| 6. Monitoring | **Yes** | Only dashboards for selected services |
| 7. On-Call | **Yes** | Scoped to selected services' on-call |
| 8. Environment | **Yes** | Only deployments/flags for selected services |
| 9. Pending PRs | **Yes** | Only PRs for branches matching selected services |
| 10. Communications | No | Always full — emails are personal, not per-service |
| 11. Meetings | No | Always full — meetings are personal |
| 12. Deadlines | No | Always full — deadlines may cross services |
| 13. Escalation | **Yes** | Only escalation paths for selected services |
| 14. Access | No | Always full — credentials are shared across services |
| 15. Known Risks | **Yes** | Only risks related to selected services + their ADRs |
| 16. OOO Plan | No | Always full — it's about you |
| 17. Return Plan | No | Always full — it's about you |

### 1.5.5 Full Auto Mode

In full auto mode, no scoping is applied. All branches, all ADRs, all services,
all sections are included without filtering. This is the default behavior described
in all other sections of this skill.
