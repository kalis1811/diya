# Local voice model licenses

## Tamil Piper Rasa voices

Diya can use an optional Tamil Piper voice from the AI4Bharat Rasa dataset:

- Female: [tinisoft/piper-ta_IN-rasa_female-medium](https://huggingface.co/tinisoft/piper-ta_IN-rasa_female-medium)
- Male: [tinisoft/piper-ta_IN-rasa_male-medium](https://huggingface.co/tinisoft/piper-ta_IN-rasa_male-medium)

The model cards identify the voice weights as CC-BY-4.0 and request attribution
to the Rasa dataset. These files are downloaded only when the setup script is
run; they are not checked into the repository.

Run `uv sync --extra voice-assets`, then choose a voice:

```powershell
uv run python scripts/setup_tamil_voice.py --voice female
```

Set the printed `BRAIN_PIPER_TAMIL_VOICE` value in the ignored `.env` file and
restart Diya. The file stem must match the downloaded model. Diya keeps the
voice files under `storage/models/piper/`. After the download, synthesis is
local and works without internet access.

Suggested attribution:

> Tamil Rasa voice model by tinisoft, trained on the AI4Bharat Rasa dataset.
> Rasa: Building Expressive Speech Synthesis Systems for Indian Languages in
> Low-resource Settings, INTERSPEECH 2024. Licensed CC-BY-4.0.
