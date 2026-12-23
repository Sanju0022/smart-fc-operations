# Decision memo: how to stop missing trucks

Sanjay Seemakurti · Smart FC portfolio project · simulated data

**Recommendation: add one picker to the evening shift (14:00–22:00).** On-time dispatch rises from 91.7% to 98.4% on
average, above the 98% target, for about AED 1,698 a week (+1.8% labour cost). That is about
1,418 fewer late orders a week, or AED 1.20 for each late order avoided.

**Problem.** Orders miss their carrier cut-off. Only 11 of 30 simulated weeks reach the 98% target. Misses come in bursts: in the
recorded three weeks, 14 of 85 trucks carried 83% of all late orders.

**Cause.** Picking is the bottleneck. Pickers are busy 91% of their available time, and an order waits 185 minutes for a picker
but no more than 13 minutes on average at pack, sort or stage.

| Option | On time (± 95% CI, points) | Weeks on target | Late orders a week | Extra cost, AED a week | Dock-to-stock |
|---|---|---|---|---|---|
| Today's team | 91.7% ± 4.5 | 11 of 30 | 1,767 | – | 2.7 h |
| **+1 evening picker** | 98.4% ± 1.1 | 23 of 30 | 349 | +1,698 | 2.7 h |
| +1 morning picker | 97.4% ± 1.4 | 20 of 30 | 546 | +1,699 | 2.7 h |
| +2 pickers (one each shift) | 99.2% ± 0.6 | 27 of 30 | 164 | +3,397 | 2.7 h |
| Move 1 receiver to picking | 97.4% ± 1.4 | 20 of 30 | 546 | about 0 | 4.0 h |
| +2 sorters (one each shift) | 92.4% ± 4.5 | 12 of 30 | 1,621 | +3,360 | 2.7 h |

**Why not the others?** Two extra sorters cost about twice as much and barely help, because sorting is not the bottleneck. Moving a receiver to picking
is free but slows inbound from 2.7 to 4.0 hours, and still ends below 98%.

**Risk.** One picker is enough on average, not every week: 7 of 30 weeks still miss the target. If every week matters, add two
(AED 3,397 a week, 27 of 30 weeks on target). There is little slack: with 10% more demand and today's team, on-time drops to 32%.

*All figures are simulated: 10 runs of 3 weeks per option, using the same random orders for each.*
