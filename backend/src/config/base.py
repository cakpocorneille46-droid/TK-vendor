from datetime import timedelta
from pathlib import Path
from decouple import config

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = 'django-insecure-5l0==^*cagkbfr3vl8v%y5oz!@lixzppnm(1mw&z+vfm=*k&o='

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

ALLOWED_HOSTS = []


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django_filters',
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'anymail',
    'core',
    'accounts',
    'catalog',
    'payments',
    'sales',
    'payouts',
]

AUTH_USER_MODEL = 'accounts.User'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Médias 
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

#  Codes de vérification (OTP) 
OTP_TTL = 600

# Nom affiché dans les emails envoyés aux exploitants.
PLATFORM_NAME = 'ticket+'

# Contact affiché aux clients de la page d'achat (vide = rien).
SUPPORT_CONTACT = config('SUPPORT_CONTACT', default='')

# Retraits : True = envoyés au prestataire dès la demande ; False = validés un
# par un par un administrateur.
PAYOUTS_AUTO_SEND = config('PAYOUTS_AUTO_SEND', default=False, cast=bool)

# API REST
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
        'accounts.permissions.IsProfileComplete',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'auth': '20/min',
        'auth_sensitive': '5/min',
    },
}

#  Jetons JWT 
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': False,
    'AUTH_HEADER_TYPES': ('Bearer',),
}



CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE

#  CELERY BEAT (tâches périodiques) 
CELERY_BEAT_SCHEDULE = {
    'release-expired-orders': {'task': 'sales.release_expired_orders', 'schedule': 60},
    'deliver-waiting-orders': {'task': 'sales.deliver_waiting_orders', 'schedule': 60},
    'payments-reannounce': {'task': 'payments.reannounce', 'schedule': 60},
    'payments-reconcile': {'task': 'payments.reconcile', 'schedule': 120},
    'payouts-reconcile': {'task': 'payouts.reconcile', 'schedule': 300},
    'audit-ledger': {'task': 'sales.audit_ledger', 'schedule': 24 * 3600},
}



LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {name} {process:d} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'verbose'},
    },
    'root': {'handlers': ['console'], 'level': 'INFO'},
}


MESSAGING = {
    "email": {
        "PRIMARY_PROVIDER": "brevo",
        "DEFAULT_PROVIDER": config("EMAIL_PROVIDER", default="console"),
        "DEFAULT_FROM_EMAIL": config("DEFAULT_FROM_EMAIL", default="webmaster@localhost"),
        "PROVIDERS": {
            "console": {
                "EMAIL_BACKEND": "utils.messages.email.backend.console.ConsoleBackend",
            },
            "brevo": {
                "EMAIL_BACKEND": "anymail.backends.brevo.EmailBackend",
                "API_KEY": config("EMAIL_BREVO_API_KEY", default=""),
            },
        },
    },
    

    "sms": {
        "PRIMARY_PROVIDER": "brevo",
        "DEFAULT_PROVIDER": config("SMS_PROVIDER", default="console"),
        "PROVIDERS": {
            "console": {},
            "brevo": {
                "API_KEY": config("SMS_BREVO_API_KEY", default=""),
                "SENDER_ID": config("SMS_SENDER_ID", default=""),
            },
        },
    },
    
    
    "whatsapp": {
        "PRIMARY_PROVIDER": "cloud_api",
        "DEFAULT_PROVIDER": config("WHATSAPP_PROVIDER", default="console"),
        "PROVIDERS": {
            "console": {},
            "cloud_api": {
                "ACCESS_TOKEN": config("WHATSAPP_ACCESS_TOKEN", default=""),
                "PHONE_NUMBER_ID": config("WHATSAPP_PHONE_NUMBER_ID", default=""),
                "API_VERSION": config("WHATSAPP_API_VERSION", default="v19.0"),
            },
        },
    },
}




PAYMENTS = {
    "DEFAULT_PROVIDER": "fake",
    "DEFAULT_CURRENCY": "XOF",
    "DEFAULT_TTL_MINUTES": 30,
    "API_TOKEN": "",       # jeton partagé avec l'app métier
    "ALLOWED_RETURN_DOMAINS": ["tonsite.example"],       # domaines autorisés pour return_url
    "PROVIDERS": {
        "fake": {  # DEV/TEST uniquement, refuse de démarrer hors DEBUG
            "CLASS": "payments.providers.fake.FakeProvider",
            "SECRET":config("FAKE_SECRET", default=""),
        },
        "fedapay": {
            "CLASS": "payments.providers.fedapay.FedaPayProvider",
            "SECRET_KEY": config("FEDAPAY_SECRET_KEY", default=""),
            "WEBHOOK_SECRET": config("FEDAPAY_WEBHOOK_SECRET", default=""),
            "ENVIRONMENT": config("FEDAPAY_ENVIRONMENT", default="sandbox"),
        },
         "monpsp": {
            "CLASS": "payments.providers.monpsp.MonPSP",
            "PUBLIC_KEY": "",
            "PRIVATE_KEY": "",
            "SECRET_KEY":"",
            "WEBHOOK_SECRET": "",
            "ENVIRONMENT": config("MONPSP_ENVIRONMENT", default="sandbox"),
        },
    },
}
