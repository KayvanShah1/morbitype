from types import SimpleNamespace

import numpy as np

from morbitype.embeddings import E5Encoder


def test_e5_prefixes_masked_pooling_and_normalization():
    seen = []

    class Tokenizer:
        def encode_batch(self, texts):
            seen.extend(texts)
            return [SimpleNamespace(ids=[3, 4, 1], attention_mask=[1, 1, 0]) for _ in texts]

    class Model:
        inputs = (SimpleNamespace(any_name="input_ids"), SimpleNamespace(any_name="attention_mask"))

        def output(self, index):
            return "hidden"

        def __call__(self, inputs):
            hidden = np.zeros((len(inputs["input_ids"]), 3, 384), dtype=np.float32)
            hidden[:, 0, 0] = 2
            hidden[:, 1, 1] = 2
            hidden[:, 2, :] = 100
            return {"hidden": hidden}

    encoder = E5Encoder.__new__(E5Encoder)
    encoder.tokenizer = Tokenizer()
    encoder.model = Model()
    passage = encoder.encode(["Cholera"], passage=True)
    query = encoder.encode(["Cólera"])
    assert seen == ["passage: Cholera", "query: Cólera"]
    np.testing.assert_allclose(passage[0, :2], [2**-0.5, 2**-0.5])
    assert np.count_nonzero(passage[0, 2:]) == 0
    np.testing.assert_allclose(np.linalg.norm(query, axis=1), [1.0])
