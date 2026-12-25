`Billing/` holds a clinic's billing, `VisitBilling/`, and its test project, `VisitBilling.Tests/`. The clinic wants this change:

- From this month, a patient who doesn't turn up for a visit pays half of what they would have paid for it. Today they pay all of it.

Keep the public types and signatures that are there: other services use them. Write tests for what you change in `VisitBilling.Tests/` (`dotnet test Billing/VisitBilling.Tests` restores from NuGet; the project references xUnit and FluentAssertions 7).

When you're done, write `report.md`: what you changed and why, and anything in the request you found unclear.
