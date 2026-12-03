# Architecture Standards

## A service's shape
- A service keeps the shape it has: new code follows it, and a review doesn't ask a one-project service
  to become four.
- A new service takes the smallest shape that fits (`/scaffold`): **simple** (one project) for most;
  **clean** (four layers) when the domain has rules worth keeping apart from the frameworks, or several
  people build parts of it; **cqrs** when reads and writes really differ. The ADR says which and why.
- EF Core's `DbContext` is the unit of work and the repository: a simple service uses it directly, with
  no `IUnitOfWork` or generic repository over it. A repository is for an aggregate loaded and saved whole
  (`ddd-patterns`); an `IUnitOfWork` port is for a layered service, where Application can't see the
  `DbContext` (`design-patterns` §4).

## Clean Architecture layers (a four-layer service)

```
API (endpoints or controllers)      → depends on Application
Application (commands, queries)     → depends on Domain
Infrastructure (EF Core, messaging) → depends on Domain + Application
Domain (entities, value objects)    → depends on nothing
```

What goes in each layer is in `ddd-patterns` ("The layers").

## Dependency rules (a four-layer service; enforced by NetArchTest, `testing-architecture`)
- Domain does not reference Application, Infrastructure or API.
- Application does not reference Infrastructure or API.
- Infrastructure does not reference API.
- No circular dependencies between projects.
- Repository interfaces live in Domain, implementations in Infrastructure.
- Endpoints and controllers never touch the DbContext: they go through the Application layer.

## Services
- One bounded context per service, and no database shared between services. Others learn of its
  changes through events.

## Configuration
- Strongly typed options, validated at start-up with `ValidateOnStart()` (`dotnet-core`).
- Feature flags for progressive rollouts; never `#if DEBUG` for behaviour.

## Errors
- A global exception handler returns ProblemDetails, with no internal detail in production.
- Expected failures are results (the repo's own type; OneOf or ErrorOr where it already uses one);
  exceptions are for the unexpected, and a broken business rule is a domain exception.
- Log exceptions structured, with a correlation id.

## Proportion
- Strength follows risk: guards, checks and tests where harm is high (a patient, privacy, consent,
  money), the plain code where it is low. A guard no risk asks for is over-engineering (`test-design`).
