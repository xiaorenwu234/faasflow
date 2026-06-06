import tensorflow as tf

def convert(h5_path, tflite_path):
    print(f"Converting {h5_path} to {tflite_path}...")
    try:
        model = tf.keras.models.load_model(h5_path)
        converter = tf.lite.TFLiteConverter.from_keras_model(model)
        # converter.optimizations = [tf.lite.Optimize.DEFAULT] # Optional: Optimize for size/latency
        tflite_model = converter.convert()
        with open(tflite_path, 'wb') as f:
            f.write(tflite_model)
        print("Success!")
    except Exception as e:
        print(f"Error converting {h5_path}: {e}")

if __name__ == "__main__":
    convert("resnet50_final_adult.h5", "adult_model.tflite")
    convert("resnet50_final_violence.h5", "violence_model.tflite")
