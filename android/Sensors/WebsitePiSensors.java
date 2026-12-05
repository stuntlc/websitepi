import android.content.Context;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

public class WebsitePiSensors {
    public static void main(String[] args) throws Exception {
        Looper.prepareMainLooper();
        Class<?> activityThread = Class.forName("android.app.ActivityThread");
        Object thread = activityThread.getMethod("systemMain").invoke(null);
        Context context = (Context) activityThread.getMethod("getSystemContext").invoke(thread);
        SensorManager manager = (SensorManager) context.getSystemService(Context.SENSOR_SERVICE);
        if (manager == null) throw new IllegalStateException("Sensor service is unavailable");

        HandlerThread worker = new HandlerThread("websitepi-sensors");
        worker.start();
        Handler handler = new Handler(worker.getLooper());
        JSONObject readings = new JSONObject();
        CountDownLatch pending = new CountDownLatch(2);
        long startTime = SystemClock.elapsedRealtimeNanos();
        SensorEventListener listener = new SensorEventListener() {
            public void onAccuracyChanged(Sensor sensor, int accuracy) {}

            public void onSensorChanged(SensorEvent event) {
                String key = event.sensor.getType() == Sensor.TYPE_ACCELEROMETER
                        ? "accelerometer" : "proximity";
                if (key.equals("accelerometer") && event.timestamp < startTime) return;
                synchronized (readings) {
                    if (readings.has(key)) return;
                    int count = key.equals("accelerometer") ? 3 : 1;
                    if (event.values.length < count) return;
                    try {
                        JSONArray values = new JSONArray();
                        for (int i = 0; i < count; i++) {
                            if (Float.isNaN(event.values[i]) || Float.isInfinite(event.values[i])) return;
                            values.put((double) event.values[i]);
                        }
                        readings.put(key, values);
                        if (key.equals("proximity")) {
                            readings.put("proximity_max_range", (double) event.sensor.getMaximumRange());
                        }
                        pending.countDown();
                    } catch (org.json.JSONException error) {
                        throw new IllegalStateException("Cannot encode sensor reading", error);
                    }
                }
            }
        };
        try {
            for (int type : new int[]{Sensor.TYPE_ACCELEROMETER, Sensor.TYPE_PROXIMITY}) {
                Sensor sensor = manager.getDefaultSensor(type);
                if (sensor == null ||
                        !manager.registerListener(listener, sensor, SensorManager.SENSOR_DELAY_NORMAL, handler)) {
                    pending.countDown();
                }
            }
            pending.await(2, TimeUnit.SECONDS);
        } finally {
            manager.unregisterListener(listener);
            worker.quitSafely();
        }
        synchronized (readings) {
            System.out.println("WEBSITEPI_SENSORS=" + readings);
        }
    }
}
