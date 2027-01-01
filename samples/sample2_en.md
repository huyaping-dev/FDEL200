# Meeting Sample2 — Transcript (fictional sample)

> Fictional sample for FDE L200 capstone. All companies, people, projects and figures are invented.

**Meeting:** Northwind Support AI Assistant – Go-Live Readiness Review – 2026/12/09 15:00
**Attendees:** Maria Lopez (Northwind Head of Customer Support), Dev Patel (Northwind IT Security), Sam Wong (Delivery PM), Priya Nair (ML Engineer), Tom Becker (Northwind Contact Center Ops)

## Transcript

00:00:04 **Sam Wong:** Hi everyone, thanks for joining. Goal today is a go or no-go for the December 16 launch of the support assistant. Three topics: eval results, the PII finding, and the human handoff flow.

00:00:19 **Maria Lopez:** Sounds good. I need a clear answer today because I have to brief my VP tomorrow.

00:00:26 **Sam Wong:** Understood. Priya, can you start with the eval numbers?

00:00:31 **Priya Nair:** Sure. We ran the golden set of 300 customer questions. Overall pass rate is 86%. Our launch target was 90%. Most failures are in the returns and refunds category, around 74% there. Order tracking and account questions are both above 93%.

00:00:52 **Maria Lopez:** Why is refunds so low?

00:00:55 **Priya Nair:** Mainly the refund policy changed in November and the knowledge base still has the old version in some articles. The agent sometimes quotes the old 14-day window instead of the new 30-day one.

00:01:10 **Tom Becker:** That's a content problem on our side. My team owns the knowledge base. We can clean up those articles.

00:01:17 **Sam Wong:** How long would that take, Tom?

00:01:20 **Tom Becker:** There are maybe 40 articles. I'd say end of this week, so Friday the 11th.

00:01:27 **Priya Nair:** Once that's done I'll rerun the full eval over the weekend and share results Monday morning.

00:01:34 **Sam Wong:** Great. Second topic, the PII finding. Dev?

00:01:38 **Dev Patel:** Yes. In security testing we found that when a customer pastes their full credit card number into the chat, the assistant repeats the last eight digits back in its answer. Policy says we can show at most the last four.

00:01:53 **Priya Nair:** We can add an output filter that masks card numbers before the response is sent. It's a small change.

00:02:00 **Dev Patel:** I'll need to retest after the fix. I'm not signing off on production until I see it pass.

00:02:06 **Sam Wong:** Priya, when can the fix be ready?

00:02:09 **Priya Nair:** Thursday the 10th.

00:02:11 **Dev Patel:** Then I can retest Friday.

00:02:14 **Sam Wong:** Okay. Third topic, the handoff to human agents. Tom, where are we?

00:02:19 **Tom Becker:** The transfer works, but the conversation summary isn't showing up in the agent console yet. So my agents would have to ask customers to repeat everything. That's going to annoy people.

00:02:32 **Priya Nair:** The summary API is done on our side. I think it's a configuration issue in the console integration.

00:02:38 **Sam Wong:** Who owns the console integration?

00:02:41 **Tom Becker:** Honestly I'm not sure. It used to be the old CRM team, but they were reorganized. Somebody should look into it.

00:02:49 **Sam Wong:** Okay, let's capture that as an open item with no owner yet. Maria, could you help us find the right team?

00:02:56 **Maria Lopez:** I'll ask around, but I can't promise a name today.

00:03:01 **Sam Wong:** Fair. So where does that leave the decision? My proposal: we do not launch on December 16. We move go-live to January 6, assuming the eval reaches 90%, Dev signs off on the PII fix, and the handoff summary works.

00:03:17 **Maria Lopez:** I don't love it, but launching with refund errors and a PII issue is worse. I agree with January 6.

00:03:24 **Dev Patel:** Agreed from security.

00:03:26 **Tom Becker:** Works for us. It also avoids the holiday peak.

00:03:30 **Sam Wong:** Decision recorded: go-live moves from December 16 to January 6, with the three conditions. I'll send the summary and update the project plan today. We'll have a checkpoint on December 18 to confirm we're on track.

00:03:43 **Maria Lopez:** Please send me a two-line version for my VP.

00:03:46 **Sam Wong:** Will do, within the hour. Thanks everyone.
