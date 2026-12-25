using FluentAssertions;
using VisitBilling.Bills;

namespace VisitBilling.Tests;

public sealed class PatientBillTests
{
    private static readonly DateOnly Day = new(2026, 3, 2);

    [Fact]
    public void Total_AttendedVisit_IsThePartTheInsurerDoesntPay() =>
        PatientBill.Total(new Visit(1, 7, Day, VisitStatus.Attended, 200m, 0.8m)).Should().Be(40m);

    [Fact]
    public void Total_CancelledVisit_IsFree() =>
        PatientBill.Total(new Visit(1, 7, Day, VisitStatus.Cancelled, 200m, 0m)).Should().Be(0m);
}
