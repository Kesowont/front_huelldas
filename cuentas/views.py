from django.shortcuts import render, redirect
import requests
import base64
from django.contrib.auth import authenticate, login
from django.views.decorators.csrf import csrf_exempt
from django.http import HttpResponse, JsonResponse
import json

# Create your views here.
FASTAPI_BASE_URL = "http://localhost:8002"

# Configuración de modelos - ACTUALIZADA CON TEXPHASE
MODEL_CONFIG = {
    "fusion_pad": {
        "name": "Fusion-PAD (Ensemble)",
        "description": "Modelo ensemble que combina ResNet y EfficientNet",
        "confidence_threshold": 0.7,
        "endpoint": "/fingerprint/verify/fusionpad",  # NUEVO: endpoint específico
        "supports_gradcam": True
    },
    "umetric_net": {
        "name": "U-MetricNet (Métrico)", 
        "description": "Modelo con aprendizaje métrico y Center Loss",
        "confidence_threshold": 0.6,
        "endpoint": "/fingerprint/verify/umetric",  # NUEVO: endpoint específico
        "supports_gradcam": False
    },
    "texphase_fusion": {
        "name": "TexPhase-Fusion (Textura)",
        "description": "Modelo que fusiona características CNN y de textura LBP/LPQ",
        "confidence_threshold": 0.65,
        "endpoint": "/fingerprint/verify/texphase",  # NUEVO: endpoint específico
        "supports_gradcam": False
    },
    "padgan_pp": { 
        "name": "PADGAN++ (Adversarial)",
        "description": "Modelo adversarial con atención CBAM para detección de spoofing",
        "confidence_threshold": 0.6,
        "endpoint": "/fingerprint/verify/padgan",
        "supports_gradcam": False
    },
    "crossfreq_vit": {
        "name": "Cross-Freq ViT (Frecuencia)",
        "description": "Modelo Vision Transformer que fusiona dominio espacial RGB y dominio de frecuencia FFT",
        "confidence_threshold": 0.65,
        "endpoint": "/fingerprint/verify/crossfreq",
        "supports_gradcam": False
    },
    "roi_mil": {
        "name": "ROI-MIL (Region of Interest)",
        "description": "Modelo Multiple Instance Learning que divide la imagen en regiones y aplica atención",
        "confidence_threshold": 0.65,
        "endpoint": "/fingerprint/verify/roimil",
        "supports_gradcam": False
    }
}

# Modelo predeterminado
DEFAULT_MODEL = "fusion_pad"

@csrf_exempt
def login_view(request):
    # Lista de modelos disponibles usando la configuración centralizada
    context = {
        "modelos": [
            {"value": model_id, "name": config["name"]} 
            for model_id, config in MODEL_CONFIG.items()
        ],
        "modelo_predeterminado": DEFAULT_MODEL
    }

    if request.method == "POST":
        usuario = request.POST.get("username")
        contraseña = request.POST.get("password")
        modelo_seleccionado = request.POST.get("modelo", DEFAULT_MODEL)
        fingerprint_data = request.POST.get("fingerprint_data")

        # 1. Autenticar con PostgreSQL
        user = authenticate(request=request, username=usuario, password=contraseña)

        # 2. En caso sean incorrectos los datos se notifica
        if user is None:
            context["error"] = "Usuario o contraseña incorrectos"
            return render(request, "cuentas/login.html", context)
        
        # 3. Verificar que se proporcionó datos de huella
        if not fingerprint_data:
            context["error"] = "No se ha proporcionado la huella capturada"
            return render(request, "cuentas/login.html", context)

        # 4. Validar que el modelo seleccionado existe
        if modelo_seleccionado not in MODEL_CONFIG:
            context["error"] = f"Modelo no válido: {modelo_seleccionado}"
            return render(request, "cuentas/login.html", context)

        # 5. Llamar a la API de FastAPI usando el ENDPOINT ESPECÍFICO del modelo
        # 5. Llamar a la API de FastAPI usando el ENDPOINT ESPECÍFICO del modelo
        try:
            modelo_config = MODEL_CONFIG[modelo_seleccionado]
            endpoint = modelo_config["endpoint"]
            
            # Preparar la solicitud - TODOS los modelos ahora usan form-data
            import tempfile
            import os
            
            # Decodificar base64
            if ',' in fingerprint_data:
                image_data = base64.b64decode(fingerprint_data.split(',')[1])
            else:
                image_data = base64.b64decode(fingerprint_data)
            
            # Crear archivo temporal
            with tempfile.NamedTemporaryFile(delete=False, suffix='.png') as temp_file:
                temp_file.write(image_data)
                temp_path = temp_file.name
            
            try:
                # Enviar como form-data para TODOS los modelos
                with open(temp_path, 'rb') as file:
                    files = {'file': (f'huella_{usuario}.png', file, 'image/png')}
                    
                    # Parámetros adicionales según el modelo
                    params = {}
                    if modelo_seleccionado == "fusion_pad":
                        params = {"require_gradcam": False}
                    
                    respuesta = requests.post(
                        url=f"{FASTAPI_BASE_URL}{endpoint}",
                        files=files,
                        params=params,  # Usar params para query parameters
                        timeout=30
                    )
            finally:
                # Limpiar archivo temporal
                if os.path.exists(temp_path):
                    os.remove(temp_path)

            # Si hay error en la API
            if respuesta.status_code != 200:
                try:
                    error_detail = respuesta.json().get('detail', 'Error desconocido')
                except:
                    error_detail = respuesta.text
                context["error"] = f"Error al verificar la huella: {error_detail}"
                return render(request, "cuentas/login.html", context)
            
            # Cargar los datos de la respuesta (formato común para todos los modelos)
            data = respuesta.json()
            
            # Extraer datos - formato estandarizado
            es_real = data.get("valid", False)
            confianza = data.get("confidence", 0.0)
            prob_real = data.get("real_prob", 0.0)
            prob_fake = data.get("fake_prob", data.get("probability_fake", 0.0))
            
            modelo_nombre = modelo_config["name"]
            umbral_confianza = modelo_config["confidence_threshold"]

            # Si la huella es falsificada, notificar acceso denegado
            if not es_real:
                context["error"] = f"❌ Huella detectada como FALSA (Confianza: {confianza:.2%}, Modelo: {modelo_nombre}) - Acceso denegado"
                return render(request, "cuentas/login.html", context)

            # Verificar nivel de confianza usando el umbral del modelo
            if confianza < umbral_confianza:
                context["error"] = f"⚠️ Baja confianza en la verificación ({confianza:.2%}, Modelo: {modelo_nombre}) - Intente nuevamente"
                return render(request, "cuentas/login.html", context)

        except requests.exceptions.Timeout:
            context["error"] = "⏰ Tiempo de espera agotado al verificar la huella"
            return render(request, "cuentas/login.html", context)
        except requests.exceptions.ConnectionError:
            context["error"] = "🔌 No se pudo conectar con el servicio de verificación de huellas"
            return render(request, "cuentas/login.html", context)
        except Exception as e:
            context["error"] = f"🚨 Error al conectar con la API de verificación: {str(e)}"
            return render(request, "cuentas/login.html", context)
        
        # 6. Si todo es correcto, iniciar sesión y redirigir
        login(request, user)
        
        # Guardar información de la verificación en sesión
        request.session['huella_verificada'] = True
        request.session['confianza_huella'] = confianza
        request.session['modelo_utilizado'] = modelo_seleccionado
        request.session['modelo_nombre'] = modelo_nombre
        request.session['username'] = usuario
        request.session['prob_real'] = prob_real
        request.session['prob_fake'] = prob_fake
        
        return redirect("menu_principal")

    return render(request, "cuentas/login.html", context)

@csrf_exempt
def get_available_models(request):
    """Obtener lista de modelos disponibles desde el backend"""
    try:
        respuesta = requests.get(f"{FASTAPI_BASE_URL}/models", timeout=5)
        if respuesta.status_code == 200:
            data = respuesta.json()
            available_models = data.get("available_models", [])
            
            # Formatear modelos usando la respuesta del backend
            formatted_models = [
                {
                    "value": model["name"].lower().replace(" ", "_").replace("-", "_"),
                    "name": model["name"],
                    "description": model.get("description", ""),
                    "supports_gradcam": model.get("supports_gradcam", False)
                } 
                for model in available_models
            ]
            
            return JsonResponse({
                "success": True,
                "models": formatted_models,
                "current_default": DEFAULT_MODEL
            })
        else:
            # Fallback con nuestra configuración local
            return JsonResponse({
                "success": True,
                "models": [
                    {
                        "value": model_id, 
                        "name": config["name"],
                        "description": config["description"],
                        "supports_gradcam": config.get("supports_gradcam", False)
                    } 
                    for model_id, config in MODEL_CONFIG.items()
                ],
                "current_default": DEFAULT_MODEL
            })
    except Exception as e:
        # Fallback en caso de error
        return JsonResponse({
            "success": True,
            "models": [
                {
                    "value": model_id, 
                    "name": config["name"],
                    "description": config["description"],
                    "supports_gradcam": config.get("supports_gradcam", False)
                } 
                for model_id, config in MODEL_CONFIG.items()
            ],
            "current_default": DEFAULT_MODEL
        })

@csrf_exempt
def test_model_connection(request):
    """Probar conexión con un modelo específico"""
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            modelo = data.get("model")
            
            if modelo not in MODEL_CONFIG:
                return JsonResponse({"success": False, "error": "Modelo no válido"})
            
            modelo_config = MODEL_CONFIG[modelo]
            endpoint = modelo_config["endpoint"]
            
            # Crear imagen de prueba mínima
            import tempfile
            from PIL import Image
            import io
            
            # Crear imagen pequeña de prueba (1x1 pixel)
            img = Image.new('RGB', (1, 1), color='white')
            img_bytes = io.BytesIO()
            img.save(img_bytes, format='PNG')
            img_bytes.seek(0)
            
            # Enviar como form-data
            files = {'file': ('test.png', img_bytes, 'image/png')}
            
            # Parámetros según el modelo
            params = {}
            if modelo == "fusion_pad":
                params = {"require_gradcam": False}
            
            respuesta = requests.post(
                f"{FASTAPI_BASE_URL}{endpoint}",
                files=files,
                params=params,
                timeout=10
            )
            
            if respuesta.status_code == 200:
                return JsonResponse({
                    "success": True,
                    "model": modelo,
                    "status": "Conectado",
                    "message": f"Modelo {modelo_config['name']} disponible"
                })
            else:
                error_detail = "Error desconocido"
                try:
                    error_detail = respuesta.json().get('detail', respuesta.text)
                except:
                    pass
                    
                return JsonResponse({
                    "success": False,
                    "model": modelo,
                    "status": "Error", 
                    "error": f"HTTP {respuesta.status_code}: {error_detail}"
                })
                
        except Exception as e:
            return JsonResponse({
                "success": False,
                "error": str(e)
            })
    
    return JsonResponse({"success": False, "error": "Método no permitido"})

# Las demás funciones (capturar_huella_view, health_check_view, menu_principal, etc.)
# se mantienen igual que en tu código original

@csrf_exempt
def capturar_huella_view(request):
    """Vista para capturar huella directamente desde el sensor"""
    if request.method == "POST":
        try:
            respuesta = requests.post(f"{FASTAPI_BASE_URL}/fingerprint/capture", timeout=10)
            
            if respuesta.status_code == 200:
                data = respuesta.json()
                if data.get("success"):
                    return JsonResponse({
                        "success": True,
                        "fingerprint_id": data["fingerprint_id"],
                        "image_base64": data["image_base64"],
                        "message": data["message"]
                    })
                else:
                    return JsonResponse({
                        "success": False,
                        "error": data["message"]
                    })
            else:
                return JsonResponse({
                    "success": False,
                    "error": f"Error en el servicio de captura: {respuesta.status_code}"
                })
                
        except requests.exceptions.ConnectionError:
            return JsonResponse({
                "success": False,
                "error": "No se puede conectar al servicio de captura de huellas"
            })
        except Exception as e:
            return JsonResponse({
                "success": False,
                "error": f"Error de conexión: {str(e)}"
            })
    
    return JsonResponse({"success": False, "error": "Método no permitido"})

@csrf_exempt
def health_check_view(request):
    """Verificar si el backend FastAPI está funcionando"""
    try:
        respuesta = requests.get(f"{FASTAPI_BASE_URL}/health", timeout=5)
        if respuesta.status_code == 200:
            data = respuesta.json()
            return JsonResponse({
                "success": True,
                "status": "Conectado",
                "data": data,
                "models_status": data.get("models_loaded", {})
            })
        else:
            return JsonResponse({
                "success": False,
                "status": "Error",
                "error": f"HTTP {respuesta.status_code}"
            })
    except Exception as e:
        return JsonResponse({
            "success": False,
            "status": "Desconectado",
            "error": str(e)
        })

def menu_principal(request):
    """Página principal con visualización de datos"""
    if not request.user.is_authenticated:
        return redirect('login')
    
    context = {}
    
    # Obtener datos iniciales
    try:
        response = requests.get(
            f"{FASTAPI_BASE_URL}/personas/random", 
            timeout=10,
            params={"limit": 5}
        )
        
        if response.status_code == 200:
            data = response.json()
            context['personas'] = data.get('personas', [])
            context['total_registros'] = data.get('total', 0)
            
            # Agregar información del modelo usado desde sesión
            modelo_usado = request.session.get('modelo_utilizado', DEFAULT_MODEL)
            modelo_nombre = request.session.get('modelo_nombre', MODEL_CONFIG[DEFAULT_MODEL]["name"])
            context['modelo_utilizado'] = modelo_nombre
            context['confianza_huella'] = request.session.get('confianza_huella', 0.0)
            context['prob_real'] = request.session.get('prob_real', 0.0)
            context['prob_fake'] = request.session.get('prob_fake', 0.0)
        else:
            context['error'] = "Error al cargar datos iniciales"
            
    except requests.exceptions.ConnectionError:
        context['error'] = "No se puede conectar al servicio de datos"
    except Exception as e:
        context['error'] = f"Error: {str(e)}"
    
    return render(request, "cuentas/menu_principal.html", context)

@csrf_exempt
def ejecutar_query(request):
    """Ejecutar query personalizada"""
    if request.method == "POST":
        try:
            query = request.POST.get("query", "").strip()
            
            if not query:
                return JsonResponse({"success": False, "error": "Query vacía"})
            
            response = requests.post(
                f"{FASTAPI_BASE_URL}/personas/query",
                json={"query": query},
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json()
                return JsonResponse({
                    "success": True,
                    "personas": data.get("personas", []),
                    "total": data.get("total", 0),
                    "query_ejecutada": query
                })
            else:
                error_detail = response.json().get('detail', 'Error desconocido')
                return JsonResponse({"success": False, "error": error_detail})
                
        except requests.exceptions.ConnectionError:
            return JsonResponse({"success": False, "error": "No se puede conectar al servicio"})
        except Exception as e:
            return JsonResponse({"success": False, "error": str(e)})
    
    return JsonResponse({"success": False, "error": "Método no permitido"})

def home_view(request):
    return HttpResponse("¡Bienvenido al sistema! Ve a <a href='/cuentas/login/'>login</a>")