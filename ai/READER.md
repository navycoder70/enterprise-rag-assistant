# Frozen reader audit

Run python evaluate_reader.py from ai with Transformers 4.57.3, PyTorch CPU and the [SmolLM2-135M weights](https://huggingface.co/HuggingFaceTB/SmolLM2-135M). The model revision is pinned. The model selects one passage or abstains by comparing logits for A/B/C/D. This tests a constrained LLM reader, not generated prose.

For 100 Turkish questions the previously retrieved top three hybrid/trigram passages are rotated by question index before scoring. 22 selections match the reference, 27 abstain and 51 select a wrong source. 1 of 10 deliberately unanswerable controls is rejected. These controls reuse fixed unrelated contexts, so they only test the reader. Latency includes tokenization and CPU inference, not retrieval or loading. 12,609 input tokens, no paid calls.

The first-ranked passage already contains the expected fact in 80 cases. Keep the extractive default. Neither free-form faithfulness nor hallucination rate can be inferred from this choice test.
