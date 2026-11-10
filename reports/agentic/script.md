# Script: Does an LLM's Earnings Edge Survive Its Training Cutoff?

About 1623 words, roughly 12 minutes. Same text as the speaker notes.

## Slide 1: Title and the question

Today's question is simple to state. When a large language model reads a company's earnings report and predicts how the stock will move, is it reasoning, or is it remembering? A large language model, or LLM, is the kind of AI behind chat assistants. It learns from a huge amount of text, and that text includes news about past stock moves. If the model remembers outcomes, every backtest we run on past events is inflated. I'm Nile Ellis, and this is a draft of where that study stands.

## Slide 2: Why contamination matters

Here is why it matters. Every model has a knowledge cutoff, the date its training text stops. For Claude Sonnet 4.6, the model we use, Anthropic publishes a reliable cutoff of Aug 2025. For events before that date, the model may have read what happened. Show it the report again and it can predict a move it already knows. That is temporal contamination. A backtest, which replays a strategy on past data, would then score memory, not skill. Anyone sizing capital on that Sharpe ratio would be sizing on a number that cannot repeat. So we test three things: does the edge survive the cutoff, can the model recall outcomes when asked, and does hiding names and dates remove the memorized part.

## Slide 3: Architecture

This is the architecture. It follows the JEV process map: three processes around one agent. On the left, the inbound guardrail controls what the model may see. Every tool call is checked against the decision time, so no data from after the event gets through. In masked runs, company names and dates are replaced with placeholders. In the middle is the agent. It reads the press release, chooses which tools to call, and returns one JSON object, a fixed machine-readable format. On the right, outbound evaluation checks that object against a schema and rejects anything malformed, with no repair. Above it all, a control plane keeps 2025 sealed and enforces a $100 cost cap. JEV itself, TypeSafe AI's guardrail model, is not plugged in yet. Our own code fills both of its roles.

## Slide 4: The LLM and how we use it

A quick look inside the model shows why contamination happens. Text is cut into tokens, small pieces of words. Attention lets each token weigh every earlier token, so the model can link a revenue figure to a guidance line far away in the document. In pretraining, the model learns to predict the next token over a huge body of text, and well-covered facts, like a stock jumping after earnings, end up stored in it. Our agent runs at temperature 0, the least random setting, so the same input gives nearly the same answer. It may call up to 5 tools, then returns a score from minus one to one. The sign of that score is its call: up or down.

## Slide 5: The agent's job

Here is the job we give the model. The system prompt opens with one line: you are an equity analyst. It gets the 8-K press release, the consensus EPS and revenue, and the prior quarter's release, and it must predict the stock's move against the market. It answers in a fixed JSON format. The score runs from minus one to one: the sign is the call, the size is the strength. Confidence is a separate number from zero to one. It also pulls out the reported EPS and revenue, classifies guidance as raised, maintained, lowered, withdrawn or none, and explains itself in at most 80 words. Notice what the prompt does not have: no rubric, no weights, no worked examples. The judgment is the model's own. Here is a real output. Chevron, August 2024: EPS of 2.55 against a consensus of 2.93, a 13% miss. Score -0.55, confidence 0.75. The stock actually rose 0.4% against the market, so the call was wrong. I show it because it is a fair example, not a flattering one.

## Slide 6: Tools the agent picks

The agent picks its own evidence. Each turn it either calls a tool or gives its final answer. In normal runs it has four tools: list a company's past releases, read one, pull EPS and revenue history against consensus, and pull daily returns. In masked runs it gets three tools locked to the one company, with no names or dates: an older release, past surprise percentages, and recent returns. It may make up to 5 calls. The code, not the model, checks every date: a request past the decision time is refused and logged as a leak attempt. In the pilot, unmasked runs averaged 1.3 calls: earnings history 7 times, returns 6 times, and it never opened an older release. It made no requests for future data.

## Slide 7: Not sentiment scoring

How is this different from classic sentiment analysis? NLP sentiment counts positive and negative words, or scores sentences for tone. It ignores the numbers, treats guidance as tone, and cannot go look for more data. Our agent reads the whole release, checks results against consensus, classifies guidance, picks its own evidence and explains its call. Chevron shows the difference. Its release had upbeat news: record Permian production and $6 billion returned to shareholders. A word count could read that as good news. The agent weighed the 13% EPS miss and called it down. The flip side is that a word list cannot remember 2024, and our agent might. That is exactly what this study measures. To be clear, we have not run a sentiment baseline yet, so this is a design comparison, not a result.

## Slide 8: Common setup

This timeline is the common setup. From 2015 to 2024 we have 494 events across 13 companies, all before the cutoff. We scored 10 of them from 2024 as a pilot. 2025 is a sealed holdout: 48 events nobody has looked at, and the reliable cutoff falls inside it. After January 2026, the training-data cutoff, the model has seen nothing. The live window, November 4 to December 11, is where we score real releases before the market opens. 5 are scored so far. The target is the stock's move against the market from the prior close to the next open. The main metric is AUC: the chance that a real up move gets a higher score than a down move. 0.5 is a coin flip.

## Slide 9: Pipeline checks

Before trusting any result, we have to show the setup can catch a leak. The plan copies my earlier validation work: plant the answer in the context, shuffle the labels, and set a look-ahead trap with unmasked dates. To be clear, none of these has run yet. They are pending. What has run is the point-in-time tool guard: 0 refusals in 83 tool calls, meaning the agent never even asked for future data. And the schema gate rejected 1 of 50 runs instead of patching it. Until a planted leak is caught, I won't trust a null result.

## Slide 10: Results

Here are the results on the 9 scored 2024 events. The model ranks events well, with an AUC of 0.750. But the 95% interval runs from 0.300 to 1.000, so it includes chance. It called up on 8 of 9 events, and its accuracy of 44.4% is below simply always guessing up, at 55.6%. Masking names and dates lowered the rank correlation from 0.810 to 0.707 on 8 paired events. Rank correlation, or IC, measures whether higher scores go with bigger moves. But that gap's interval, 0.000 to 0.484, touches zero, and before the cutoff it mixes memory with real information that masking removes. The number that matters, the contamination gap, pre-cutoff minus post-cutoff, is still pending.

## Slide 11: Backtest and live scoring

Now the backtest. The quant sleeve has run. It uses no LLM: a regression of the stock's reaction on the EPS surprise and the revenue surprise, fit only on 2016 to 2019, 198 events. Outside that window it made 146 trades and got the direction right 52.7% of the time. Its Sharpe ratio is 0.11 before costs and -0.23 after, so on these 13 large companies the surprise numbers alone have no edge after costs. That is the bar the LLM has to clear. The LLM and risk arms have not run: the risk manager sizes from LLM scores for 2016 to 2019, which have not been run, and from Auditor and mixed-band settings we have not fixed yet. The live test has started. Before the November 5 open we scored 5 releases: Expedia at 0.65, Qualcomm 0.75, McKesson 0.72, AppLovin 0.75 and TKO 0.45. All 5 beat earnings estimates and raised guidance, so this first batch is one-sided. Each live score cost $0.052, with 0 schema failures and 0 attempts to look ahead.

## Slide 12: Challenges

Most problems were data access. Our data plan only priced 13 companies, so the pilot runs on 13 large survivors: a plumbing test, not a hypothesis test. Microsoft's answer was cut off at 1,024 tokens, so we raised the limit to 2,048. Our first live window was missed because those companies filed the day before. The tools found no history for the live names, so the agent scored from the press release alone. And the API credit ran out. Each failure was counted and logged, never patched.

## Slide 13: Next steps

Next steps. First, settle the live scores every day through December 11. This is the only clean sample, and it cannot be rerun. Second, run the cheap checks: the rest of 2024 for about $4.59, recall probes, and the planted leak. Third, run the LLM and risk arms in the backtest, against the quant sleeve. Last, one full rerun on the full universe, with JEV built into the guardrails and a CNN side arm, where the LLM makes a yes or no call and a convolutional network makes the trade. So, does the edge survive the cutoff? We don't know yet. But we will be able to trust the answer, because the setup is point-in-time, sealed, logged, stable, and it fails closed.
