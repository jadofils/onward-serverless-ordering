LAB: From Order to Doorstep Without Dropping a Parcel 

Module: Serverless and Event Driven Applications on AWS  |  Week (M) 6 

1. Business Scenario 

Onward Logistics is launching a self service app for ordering and delivery. Customers create an account and place orders. Riders, whom Onward has already hired, are given accounts by the company. A rider is told when a new order is waiting, delivers it and photographs the parcel at the door as proof. The customer is then told the order has been delivered. The company has no appetite for servers it must look after, and its last system had one habit that cost it dearly: when one part misbehaved, everything stopped. A fault in sending emails once blocked customers from placing orders on a busy sales day. 

In a planning meeting, four leaders set out what they need: 

Chief Technology Officer: "A problem in one component of the system must never stop the other components. If the rider alerts break, customers must still be able to order. If the customer emails break, riders must still be able to deliver. And when a broken part comes back, nothing it missed may be forgotten." 

Head of Operations: "A rider who is never told about an order is a parcel that never moves, and a customer who gets the same confirmation three times stops trusting us. Every order must reach the riders, and every delivery must be confirmed to its customer once." 

Head of Security: "Customers and riders are different people with different rights. Nobody may become a rider by signing up, and a rider must never be able to act as a customer, or the other way round, whatever they do to our web page. Riders need to know what to deliver, not who the customer is. Photo files are large and private: we do not want to pay to push them through our own systems, and nobody outside Onward may be able to view them." 

Finance Lead: "We pay for servers that sit idle at night. Show me what this costs when nobody is using it, and what it costs for every thousand orders, and why you chose it." 

For background on the company, its stakeholders and its standards, read the Client Profile: Onward Logistics 

2. What the Client Expects 

These are the objectives. How you achieve them is your design. 

Customers can create their own account and sign in. Riders cannot sign themselves up: Onward creates rider accounts ahead of time, and your deployment must make it easy to create at least two. 

One web app serves both groups. A customer sees customer screens and a rider sees rider screens, decided by who signed in. 

A customer can place an order and later see whether it is still waiting or has been delivered. 

Every rider is told by email when a new order is placed, without further setup beyond confirming their email address, and can see the open orders in the app. 

A rider can complete an order by providing a photo of the delivery. The customer is then told by email, and sees the order marked as delivered. 

A fault in any one part of the system (taking orders, alerting riders, completing deliveries, alerting customers) does not stop the other parts from doing their jobs. 

Work that a failed part missed is completed once that part recovers, with nothing lost and no email sent twice. 

The part that takes orders and the part that handles deliveries each keep their own data, and learn about each other only through what has happened, not by reaching into each other. 

Nothing runs, and nothing is billed for compute, when nobody is using the system. Show the Finance Lead what it costs. 

Prove to the CTO, the Head of Operations, the Head of Security and the Finance Lead that every objective is met. 

Stretch objective: beyond the normal flow, make sure an order that has been saved can never be silently left unannounced, even if something fails at the worst possible moment between saving it and telling anyone about it. This needs research beyond what was taught in class: find out how systems close this gap, compare the options, and justify the one you choose. 

3. Mandatory Technical Requirements 

Build the system serverless: no servers or containers that you manage, for any part of it. 

Design it as an event driven system made of small parts with separate responsibilities. A part announces what has happened, and other parts react to it. Parts must not call each other directly. 

Define everything in one AWS SAM template in one version controlled repository, including a frontend hosted by AWS Amplify. Rider accounts must be seeded and not open for sign up. 

Structure the project for two environments, test and production, in two different Regions of the same account, using the SAM pipeline tooling. Deploy only one of them. The other must be deployable from the same template with no edits, and you must be able to explain how. 

Build the backend in the language your instructor assigns (Python or Java). 

Provide one web frontend for both groups. It must let a customer sign up, sign in, place orders and view them, and let a rider sign in, see open orders and complete one with a photo. The frontend must be minimal ui. It is not the focus of grading. 

Sign in and role separation must be enforced by the backend. The frontend is only the presentation. 

Every message between parts must be handled reliably: it is retried if its consumer fails, a message that can never be processed is set aside where you can inspect it, and a repeated message does no harm. 

Email notifications are sent through a managed AWS capability. Recipients will have to confirm their address before they receive mail. That is expected in this lab. 

Photos must go from the rider's browser to storage without passing through your own backend code. 

Each part of the system keeps its own data in a managed store. 

Never commit credentials, passwords or access tokens. If your frontend hosting needs a token to reach your repository, create it yourself and keep it out of the repository and out of plain text. 

Follow the company standards in the Client Profile, including naming and tags. 

4. Stage 1: Discovery (Before You Build) 

Complete a discovery report before you build anything, using the Discovery Report Template. Fill it in and share the link when you submit. It has two parts: 

What you found: common solutions that exist for this kind of problem, and what happens with no solution. 

Business value: your chosen approach, the AWS services you plan to use, and how each will be configured, and who benefits. 

No service is named in this brief. Finding the right ones is your job, and your discovery report must show it: 

Two approaches: compare how a traditional server-based approach and a serverless event driven approach would each handle this situation. Cover failure behaviour, cost when idle and under load, scaling, and the work of running it. 

The components you need: list every capability your design needs (for example, knowing who a user is, running code, holding data, telling other parts what happened). For each, name the AWS service you chose, the options you rejected, and why. A service with no job you can justify does not belong in your design. 

How it fits together: explain how a message travels through your design from an order being placed to a customer being told, and what happens to it if any part on the way is broken, slow, or sends it twice. 

For every stakeholder requirement above, show how your design meets it, the key technical settings involved, and the research that supports your choice. 

5. Stage 2: Build and Prove 

Design and build a solution that meets the objectives and the mandatory technical requirements. You decide the design, including how the parts are separated, how they communicate, how roles are enforced and how photos are protected. Create an architecture diagram of your solution. Be ready to demonstrate the client's checks live, including checks where your instructor breaks one part of the system while you watch. 

The client will check that: 

A new customer can sign up and confirm their email as well as sign in to orders homepage. Seeded riders can sign in and see rider screens. There is no way to sign up as a rider. 

A direct request to the backend with the wrong role is refused, not just hidden in the page. 

When a customer places an order (no payment logic is required), every rider receives an email and the order appears in the riders' list. 

When a rider completes an order with a photo, only the customer who made the order receives the delivery email and the order shows as delivered. 

Riders cannot see customer personal details such as email addresses. 

With any one part broken, the other parts still do their jobs. Your instructor will choose the part. 

After the broken part is repaired, the work it missed is completed without loss, and nobody receives a duplicate email. 

A malformed or unprocessable message does not block good ones, and you can show where it ended up and why. 

A direct request for a stored photo is refused, and the photo did not travel through your backend code. 

No credentials or tokens appear in the repository, including in anything used to create the riders. 

The second environment can be deployed from the same template with no edits, and the whole system can be rebuilt from the repository. 

6. Deliverables 

Discovery report: a link to your completed report, including the two-approach comparison and the components you chose. 

Lab deliverables: a link to the repository holding your SAM project: the template, backend code, frontend and pipeline configuration. 

Architecture diagram: a link to a diagram showing every part of the system, how each part communicates with the others, what is public and what is private, and what happens to each flow when one part fails. 

Live review: walk through your code, demonstrate the client's checks, and defend your reasoning. 

7. Rubric 

Discovery report (approach comparison, component choices and business value): 20% 

Core solution meets the objectives and technical requirements: 50% 

Architecture diagram: 10% 

Demonstrate understanding of solution in live review: 20% 

 

8. Submission 

Submission Type: Form link (discovery report link, repository link and architecture diagram link) 

Grading: Live Review Session 