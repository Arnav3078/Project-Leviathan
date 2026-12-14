/*
 * Clean open-source AOSP AIDL Vibrator HAL shim for Samsung Galaxy M51 (SM-M515F).
 * Implements android.hardware.vibrator.IVibrator/default (V4) over kernel timed_output/leds sysfs
 * so One UI 9.5 (Android 17) VibratorManagerService drives M51 haptic motor natively without 3rd-party blobs.
 */

#if defined(__clang__)
typedef __SIZE_TYPE__ size_t;
typedef __UINTPTR_TYPE__ uintptr_t;
typedef signed char int8_t;
typedef unsigned char uint8_t;
typedef int int32_t;
typedef unsigned int uint32_t;
#define NULL ((void *)0)
#endif

/* Minimal freestanding bionic/POSIX ABI declarations (resolved dynamically via libc.so / libbinder_ndk.so) */
extern int open(const char *pathname, int flags, ...);
extern long write(int fd, const void *buf, size_t count);
extern long read(int fd, void *buf, size_t count);
extern int close(int fd);
extern int access(const char *pathname, int mode);
extern int usleep(uint32_t usec);
extern int snprintf(char *str, size_t size, const char *format, ...);
extern size_t strlen(const char *s);
extern int pthread_create(void *thread, const void *attr, void *(*start_routine)(void *), void *arg);
extern int pthread_detach(uintptr_t thread);
extern int pthread_mutex_lock(void *mutex);
extern int pthread_mutex_unlock(void *mutex);
extern void *malloc(size_t size);
extern void free(void *ptr);

#define O_WRONLY 1
#define O_RDONLY 0
#define F_OK 0

/* NDK Binder C ABI */
typedef struct AIBinder AIBinder;
typedef struct AIBinder_Class AIBinder_Class;
typedef struct AParcel AParcel;
typedef struct AStatus AStatus;
typedef int32_t binder_status_t;
typedef uint32_t transaction_code_t;
typedef uint32_t binder_flags_t;

typedef void *(*AIBinder_Class_onCreate)(void *args);
typedef void (*AIBinder_Class_onDestroy)(void *userData);
typedef binder_status_t (*AIBinder_Class_onTransact)(
    AIBinder *binder, transaction_code_t code, const AParcel *in, AParcel *out);

extern AIBinder_Class *AIBinder_Class_define(
    const char *interfaceDescriptor,
    AIBinder_Class_onCreate onCreate,
    AIBinder_Class_onDestroy onDestroy,
    AIBinder_Class_onTransact onTransact);
extern AIBinder *AIBinder_new(const AIBinder_Class *clazz, void *args);
extern void AIBinder_markVintfStability(AIBinder *binder);
extern void AIBinder_incStrong(AIBinder *binder);
extern void AIBinder_decStrong(AIBinder *binder);
extern int AIBinder_associateClass(AIBinder *binder, const AIBinder_Class *clazz);
extern binder_status_t AIBinder_prepareTransaction(AIBinder *binder, AParcel **in);
extern binder_status_t AIBinder_transact(
    AIBinder *binder, transaction_code_t code, AParcel **in, AParcel **out, binder_flags_t flags);

extern AStatus *AStatus_newOk(void);
extern AStatus *AStatus_fromExceptionCode(int32_t exception);
extern void AStatus_delete(AStatus *status);

extern binder_status_t AParcel_readInt32(const AParcel *parcel, int32_t *value);
extern binder_status_t AParcel_readByte(const AParcel *parcel, int8_t *value);
extern binder_status_t AParcel_readFloat(const AParcel *parcel, float *value);
extern binder_status_t AParcel_readStrongBinder(const AParcel *parcel, AIBinder **binder);
extern binder_status_t AParcel_writeStatusHeader(AParcel *parcel, const AStatus *status);
extern binder_status_t AParcel_writeInt32(AParcel *parcel, int32_t value);
extern binder_status_t AParcel_writeInt32Array(AParcel *parcel, const int32_t *arrayData, int32_t length);
extern binder_status_t AParcel_writeString(AParcel *parcel, const char *string, int32_t length);
extern void AParcel_delete(AParcel *parcel);

extern binder_status_t AServiceManager_addService(AIBinder *binder, const char *instance);
extern int AServiceManager_registerLazyService(AIBinder *binder, const char *instance);
extern int ABinderProcess_setThreadPoolMaxThreadCount(uint32_t numThreads);
extern void ABinderProcess_startThreadPool(void);
extern void ABinderProcess_joinThreadPool(void);

/* CRT startup for bionic libc.so */
typedef struct {
    void (**preinit_array)(void);
    void (**init_array)(void);
    void (**fini_array)(void);
} Structors;
extern void __libc_init(void *raw_args, void (*onexit)(void), int (*slingshot)(int, char **, char **), const Structors *structors);

int main_entry(int argc, char **argv, char **envp);

__attribute__((naked)) void _start(void) {
    __asm__ volatile(
        "mov x0, sp\n"
        "mov x1, #0\n"
        "adrp x2, main_entry\n"
        "add x2, x2, :lo12:main_entry\n"
        "adrp x3, __crt_structors\n"
        "add x3, x3, :lo12:__crt_structors\n"
        "bl __libc_init\n"
    );
}

__attribute__((used)) const Structors __crt_structors = {0, 0, 0};

/* AIDL constants */
#define VIB_DESCRIPTOR "android.hardware.vibrator.IVibrator"
#define CB_DESCRIPTOR  "android.hardware.vibrator.IVibratorCallback"
#define VIB_VERSION 4
#define VIB_HASH "dec155403ea3aa5395b0226de399873712b16082"

#define CAP_ON_CALLBACK       (1 << 0)
#define CAP_PERFORM_CALLBACK  (1 << 1)
#define CAP_AMPLITUDE_CONTROL (1 << 2)

#define TRANS_GET_CAPABILITIES 1
#define TRANS_OFF              2
#define TRANS_ON               3
#define TRANS_PERFORM          4
#define TRANS_GET_EFFECTS      5
#define TRANS_SET_AMPLITUDE    6
#define TRANS_GET_HASH         0xfffffe
#define TRANS_GET_VERSION      0xffffff

#define FLAG_ONEWAY 1
#define EX_UNSUPPORTED_OPERATION (-7)

static const int32_t kSupportedEffects[] = {0, 1, 2, 5}; /* CLICK, DOUBLE_CLICK, TICK, HEAVY_CLICK */
static AIBinder_Class *g_cb_class = NULL;
static uint8_t g_mutex[64];
static uint32_t g_seq = 0;

static const char *kTimedEnable = "/sys/class/timed_output/vibrator/enable";
static const char *kTimedIntensity = "/sys/class/timed_output/vibrator/intensity";
static const char *kLedsDuration = "/sys/class/leds/vibrator/duration";
static const char *kLedsActivate = "/sys/class/leds/vibrator/activate";
static const char *kLedsState = "/sys/class/leds/vibrator/state";

static int write_sysfs_str(const char *path, const char *val) {
    int fd = open(path, O_WRONLY);
    if (fd < 0) return -1;
    size_t len = strlen(val);
    long n = write(fd, val, len);
    close(fd);
    return (n == (long)len) ? 0 : -1;
}

static void vib_hw_on(int32_t timeout_ms) {
    char buf[32];
    snprintf(buf, sizeof(buf), "%d", timeout_ms);
    if (access(kLedsDuration, F_OK) == 0 && access(kLedsActivate, F_OK) == 0) {
        if (access(kLedsState, F_OK) == 0) write_sysfs_str(kLedsState, "1");
        write_sysfs_str(kLedsDuration, buf);
        write_sysfs_str(kLedsActivate, "1");
    } else {
        write_sysfs_str(kTimedEnable, buf);
    }
}

static void vib_hw_off(void) {
    if (access(kLedsActivate, F_OK) == 0) {
        write_sysfs_str(kLedsActivate, "0");
    } else {
        write_sysfs_str(kTimedEnable, "0");
    }
}

static void vib_hw_set_amplitude(float amp) {
    if (access(kTimedIntensity, F_OK) != 0) return;
    if (amp < 0.0f) amp = 0.0f;
    if (amp > 1.0f) amp = 1.0f;
    int scaled = (int)(amp * 10000.0f);
    if (scaled < 1000 && amp > 0.0f) scaled = 1000;
    char buf[32];
    snprintf(buf, sizeof(buf), "%d", scaled);
    write_sysfs_str(kTimedIntensity, buf);
}

struct cb_task {
    AIBinder *cb;
    int32_t ms;
    uint32_t seq;
};

static void *cb_thread(void *arg) {
    struct cb_task *t = (struct cb_task *)arg;
    int32_t rem = t->ms;
    while (rem > 0 && g_seq == t->seq) {
        int32_t step = rem > 10 ? 10 : rem;
        usleep((uint32_t)step * 1000u);
        rem -= step;
    }
    if (t->cb) {
        if (g_seq == t->seq && AIBinder_associateClass(t->cb, g_cb_class)) {
            AParcel *in = NULL;
            AParcel *out = NULL;
            if (AIBinder_prepareTransaction(t->cb, &in) == 0) {
                AIBinder_transact(t->cb, 1 /* onComplete */, &in, &out, FLAG_ONEWAY);
            }
            if (out) AParcel_delete(out);
        }
        AIBinder_decStrong(t->cb);
    }
    free(t);
    return NULL;
}

static void schedule_callback(AIBinder *cb, int32_t ms, uint32_t seq) {
    if (!cb) return;
    struct cb_task *t = (struct cb_task *)malloc(sizeof(struct cb_task));
    if (!t) {
        AIBinder_decStrong(cb);
        return;
    }
    t->cb = cb; /* already +1 ref from AParcel_readNullableStrongBinder */
    t->ms = ms;
    t->seq = seq;
    uintptr_t tid = 0;
    if (pthread_create(&tid, NULL, cb_thread, t) == 0) {
        pthread_detach(tid);
    } else {
        AIBinder_decStrong(cb);
        free(t);
    }
}

static void *on_create(void *args) { return args; }
static void on_destroy(void *ud) { (void)ud; }

static binder_status_t write_ok(AParcel *out) {
    AStatus *st = AStatus_newOk();
    binder_status_t r = AParcel_writeStatusHeader(out, st);
    AStatus_delete(st);
    return r;
}

static binder_status_t write_unsupported(AParcel *out) {
    AStatus *st = AStatus_fromExceptionCode(EX_UNSUPPORTED_OPERATION);
    binder_status_t r = AParcel_writeStatusHeader(out, st);
    AStatus_delete(st);
    return r;
}

static int32_t effect_duration_ms(int32_t effect_id, int8_t strength) {
    int32_t base = 20;
    if (effect_id == 1 /* DOUBLE_CLICK */) base = 40;
    else if (effect_id == 2 /* TICK */) base = 12;
    else if (effect_id == 5 /* HEAVY_CLICK */) base = 30;
    if (strength == 0 /* LIGHT */) base = (base * 7) / 10;
    else if (strength == 2 /* STRONG */) base = (base * 13) / 10;
    return base < 8 ? 8 : base;
}

static binder_status_t vib_on_transact(
    AIBinder *binder, transaction_code_t code, const AParcel *in, AParcel *out) {
    (void)binder;
    switch (code) {
        case TRANS_GET_CAPABILITIES: {
            int32_t caps = CAP_ON_CALLBACK | CAP_PERFORM_CALLBACK;
            if (access(kTimedIntensity, F_OK) == 0) caps |= CAP_AMPLITUDE_CONTROL;
            write_ok(out);
            return AParcel_writeInt32(out, caps);
        }
        case TRANS_OFF: {
            pthread_mutex_lock(g_mutex);
            g_seq++;
            vib_hw_off();
            pthread_mutex_unlock(g_mutex);
            return write_ok(out);
        }
        case TRANS_ON: {
            int32_t ms = 0;
            AIBinder *cb = NULL;
            if (AParcel_readInt32(in, &ms) != 0) return -22;
            AParcel_readStrongBinder(in, &cb);
            pthread_mutex_lock(g_mutex);
            uint32_t seq = ++g_seq;
            vib_hw_on(ms);
            pthread_mutex_unlock(g_mutex);
            schedule_callback(cb, ms, seq);
            return write_ok(out);
        }
        case TRANS_PERFORM: {
            int32_t eff = 0;
            int8_t strength = 1;
            AIBinder *cb = NULL;
            if (AParcel_readInt32(in, &eff) != 0) return -22;
            if (AParcel_readByte(in, &strength) != 0) return -22;
            AParcel_readStrongBinder(in, &cb);
            int supported = 0;
            for (size_t i = 0; i < sizeof(kSupportedEffects) / sizeof(kSupportedEffects[0]); ++i) {
                if (kSupportedEffects[i] == eff) { supported = 1; break; }
            }
            if (!supported) {
                if (cb) AIBinder_decStrong(cb);
                return write_unsupported(out);
            }
            int32_t ms = effect_duration_ms(eff, strength);
            pthread_mutex_lock(g_mutex);
            uint32_t seq = ++g_seq;
            vib_hw_on(ms);
            pthread_mutex_unlock(g_mutex);
            schedule_callback(cb, ms, seq);
            write_ok(out);
            return AParcel_writeInt32(out, ms);
        }
        case TRANS_GET_EFFECTS: {
            write_ok(out);
            return AParcel_writeInt32Array(
                out, kSupportedEffects, (int32_t)(sizeof(kSupportedEffects) / sizeof(kSupportedEffects[0])));
        }
        case TRANS_SET_AMPLITUDE: {
            float amp = 1.0f;
            if (AParcel_readFloat(in, &amp) != 0) return -22;
            pthread_mutex_lock(g_mutex);
            vib_hw_set_amplitude(amp);
            pthread_mutex_unlock(g_mutex);
            return write_ok(out);
        }
        case TRANS_GET_VERSION: {
            write_ok(out);
            return AParcel_writeInt32(out, VIB_VERSION);
        }
        case TRANS_GET_HASH: {
            write_ok(out);
            return AParcel_writeString(out, VIB_HASH, (int32_t)sizeof(VIB_HASH) - 1);
        }
        default:
            return write_unsupported(out);
    }
}

static binder_status_t cb_on_transact(
    AIBinder *binder, transaction_code_t code, const AParcel *in, AParcel *out) {
    (void)binder; (void)code; (void)in; (void)out;
    return -1;
}

__attribute__((used)) int main_entry(int argc, char **argv, char **envp) {
    (void)argc; (void)argv; (void)envp;
    ABinderProcess_setThreadPoolMaxThreadCount(4);
    ABinderProcess_startThreadPool();

    g_cb_class = AIBinder_Class_define(CB_DESCRIPTOR, on_create, on_destroy, cb_on_transact);
    AIBinder_Class *vib_class = AIBinder_Class_define(VIB_DESCRIPTOR, on_create, on_destroy, vib_on_transact);
    AIBinder *binder = AIBinder_new(vib_class, NULL);
    AIBinder_markVintfStability(binder);
    AServiceManager_addService(binder, VIB_DESCRIPTOR "/default");
    ABinderProcess_joinThreadPool();
    return 0;
}
