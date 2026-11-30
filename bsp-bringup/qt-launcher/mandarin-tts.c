// Usage: mandarin-tts output.wav [lexicon.txt]. The default uses the model's original lexicon.
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include "c-api.h"

#define MODEL "/opt/edge-ai/mandarin-tts/vits-piper-zh_CN-xiao_ya-medium-int8/"
int main(int argc, char **argv) {
    char *text = NULL;
    size_t size = 0;
    if (argc != 2 && argc != 3)
        return 1;
    SherpaOnnxOfflineTtsConfig config = {0};
    config.model.vits.model = MODEL "zh_CN-xiao_ya-medium.onnx";
    config.model.vits.lexicon = argc == 3 ? argv[2] : MODEL "lexicon.txt";
    config.model.vits.tokens = MODEL "tokens.txt";
    config.model.num_threads = 3;
    config.model.provider = "cpu";
    config.max_num_sentences = 1;
    config.rule_fsts = MODEL "phone.fst," MODEL "date.fst," MODEL "number.fst";
    const SherpaOnnxOfflineTts *tts = SherpaOnnxCreateOfflineTts(&config);
    if (!tts) {
        free(text);
        return 1;
    }
    while (getdelim(&text, &size, 0, stdin) > 0) {
        const SherpaOnnxGeneratedAudio *audio = SherpaOnnxOfflineTtsGenerate(tts, text, 0, 1.f);
        int ok = audio && audio->n > 0 &&
                 SherpaOnnxWriteWave(audio->samples, audio->n, audio->sample_rate, argv[1]);
        if (audio)
            SherpaOnnxDestroyOfflineTtsGeneratedAudio(audio);
        puts(ok ? "done" : "failed");
        fflush(stdout);
    }
    SherpaOnnxDestroyOfflineTts(tts);
    free(text);
    return 0;
}
