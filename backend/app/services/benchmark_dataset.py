"""
Oracto NLP Benchmark Dataset
============================
10 prompts covering simple, moderate and complex queries,
each with a verified reference answer.

Prompts are intentionally factual and short so the reference answer
is objectively checkable and scoring is meaningful.
"""

BENCHMARK_DATASET = [
    {
        "id": 1,
        "category": "simple",
        "prompt": "What is the capital of France?",
        "reference": "The capital of France is Paris.",
    },
    {
        "id": 2,
        "category": "simple",
        "prompt": "What is the chemical formula for water?",
        "reference": "The chemical formula for water is H2O.",
    },
    {
        "id": 3,
        "category": "simple",
        "prompt": "How many days are in a leap year?",
        "reference": "A leap year has 366 days.",
    },
    {
        "id": 4,
        "category": "simple",
        "prompt": "What planet is closest to the Sun?",
        "reference": "Mercury is the planet closest to the Sun.",
    },
    {
        "id": 5,
        "category": "moderate",
        "prompt": "What is the speed of light in a vacuum?",
        "reference": (
            "The speed of light in a vacuum is approximately "
            "299,792,458 metres per second, often rounded to "
            "3 times 10 to the power of 8 metres per second."
        ),
    },
    {
        "id": 6,
        "category": "moderate",
        "prompt": "Who wrote the play Hamlet?",
        "reference": (
            "Hamlet was written by William Shakespeare, "
            "believed to have been written around 1600 to 1601."
        ),
    },
    {
        "id": 7,
        "category": "moderate",
        "prompt": "What is the Pythagorean theorem?",
        "reference": (
            "The Pythagorean theorem states that in a right-angled triangle, "
            "the square of the length of the hypotenuse equals the sum of the "
            "squares of the lengths of the other two sides: a squared plus "
            "b squared equals c squared."
        ),
    },
    {
        "id": 8,
        "category": "moderate",
        "prompt": "What gas do plants absorb during photosynthesis?",
        "reference": (
            "During photosynthesis, plants absorb carbon dioxide from the air. "
            "They use sunlight and water to convert carbon dioxide into glucose "
            "and release oxygen as a by-product."
        ),
    },
    {
        "id": 9,
        "category": "complex",
        "prompt": (
            "Explain the difference between supervised and "
            "unsupervised machine learning."
        ),
        "reference": (
            "Supervised learning trains a model on labelled data, where each "
            "input has a known correct output, so the model learns to map "
            "inputs to outputs. Examples include classification and regression. "
            "Unsupervised learning trains on unlabelled data and finds hidden "
            "patterns or structure without predefined outputs. Examples include "
            "clustering and dimensionality reduction."
        ),
    },
    {
        "id": 10,
        "category": "complex",
        "prompt": (
            "What causes the seasons on Earth?"
        ),
        "reference": (
            "Earth's seasons are caused by the tilt of its rotational axis "
            "at approximately 23.5 degrees relative to its orbital plane around "
            "the Sun. As Earth orbits the Sun throughout the year, different "
            "hemispheres receive more direct sunlight at different times, "
            "causing summer in the tilted-toward hemisphere and winter in the "
            "tilted-away hemisphere."
        ),
    },
]
