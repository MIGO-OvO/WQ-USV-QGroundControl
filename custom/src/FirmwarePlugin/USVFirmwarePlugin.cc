/****************************************************************************
 *
 * USV Firmware Plugin Implementation - 无人船固件插件实现
 *
 * 同时支持 ArduPilot 和 PX4 固件
 *
 ****************************************************************************/

#include "USVFirmwarePlugin.h"
#include "MissionItem.h"
#include "MissionManager.h"
#include "QGCApplication.h"
#include "Vehicle.h"

#include <algorithm>
#include <QtCore/QLoggingCategory>

Q_LOGGING_CATEGORY(USVFirmwarePluginLog, "USV.FirmwarePlugin")

/*===========================================================================*/
// USVArduPilotFirmwarePlugin - ArduPilot 实现
/*===========================================================================*/

USVArduPilotFirmwarePlugin::USVArduPilotFirmwarePlugin(QObject *parent)
    : ArduRoverFirmwarePlugin(parent)
{
    qCDebug(USVFirmwarePluginLog) << "USVArduPilotFirmwarePlugin created";
}

USVArduPilotFirmwarePlugin::~USVArduPilotFirmwarePlugin()
{
}

QString USVArduPilotFirmwarePlugin::vehicleImageOpaque(const Vehicle *vehicle) const
{
    Q_UNUSED(vehicle)
    return QStringLiteral("/qmlimages/Boat.svg");
}

QString USVArduPilotFirmwarePlugin::vehicleImageOutline(const Vehicle *vehicle) const
{
    Q_UNUSED(vehicle)
    return QStringLiteral("/qmlimages/Boat.svg");
}

QString USVArduPilotFirmwarePlugin::brandImageIndoor(const Vehicle *vehicle) const
{
    Q_UNUSED(vehicle)
    return QStringLiteral("/custom/img/usv-logo-white.png");
}

QString USVArduPilotFirmwarePlugin::brandImageOutdoor(const Vehicle *vehicle) const
{
    Q_UNUSED(vehicle)
    return QStringLiteral("/custom/img/usv-logo-black.png");
}

QMap<QString, FactGroup*>* USVArduPilotFirmwarePlugin::factGroups()
{
    // Vehicle consumes this map once in _commonInit. Each vehicle owns its data.
    _nameToFactGroupMap["usvPayload"] = new USVPayloadFactGroup(this);
    return &_nameToFactGroupMap;
}

void USVArduPilotFirmwarePlugin::initializeVehicle(Vehicle *vehicle)
{
    ArduRoverFirmwarePlugin::initializeVehicle(vehicle);
    if (auto *payload = qobject_cast<USVPayloadFactGroup*>(vehicle->getFactGroup(QStringLiteral("usvPayload")))) {
        payload->setParent(vehicle);
        payload->setVehicleId(vehicle->id());
    }
}

QString USVArduPilotFirmwarePlugin::pauseFlightMode() const
{
    return _loiterFlightMode;
}

void USVArduPilotFirmwarePlugin::startMission(Vehicle *vehicle) const
{
    if (vehicle->usvSafetyLocked()) {
        return;
    }
    const auto &items = vehicle->missionManager()->missionItems();
    const bool sampling = std::any_of(items.cbegin(), items.cend(), [](const MissionItem *item) {
        return item->command() == MAV_CMD_NAV_SCRIPT_TIME && item->param1() == 1.0;
    });
    if (sampling) {
        auto *payload = qobject_cast<USVPayloadFactGroup*>(vehicle->getFactGroup(QStringLiteral("usvPayload")));
        if (!payload || !payload->linkActive()->rawValue().toBool()) {
            qgcApp()->showAppMessage(tr("等待载荷遥测，再启动采样航线。"));
            return;
        }
        const auto fresh = payload->freshFields();
        if (!fresh.contains(QStringLiteral("adsState")) || !fresh.contains(QStringLiteral("spectrometerValid")) ||
            !fresh.contains(QStringLiteral("baselineSet")) || !fresh.contains(QStringLiteral("status"))) {
            qgcApp()->showAppMessage(tr("等待载荷遥测，再启动采样航线。"));
            return;
        }
        if (payload->adsState()->rawValue().toInt() != 3 || !payload->spectrometerValid()->rawValue().toBool() ||
            !payload->baselineSet()->rawValue().toBool()) {
            qgcApp()->showAppMessage(tr("先启动分光并设置基线，再启动采样航线。"));
            return;
        }
        const int status = payload->status()->rawValue().toInt();
        if (status != 0 && status != 6 && status != 9 && status != 13) {
            qgcApp()->showAppMessage(tr("等待载荷空闲，再启动采样航线。"));
            return;
        }
    }
    ArduRoverFirmwarePlugin::startMission(vehicle);
}

/*===========================================================================*/
// USVPX4FirmwarePlugin - PX4 实现
/*===========================================================================*/

USVPX4FirmwarePlugin::USVPX4FirmwarePlugin(QObject *parent)
    : PX4FirmwarePlugin()
{
    setParent(parent);
    qCDebug(USVFirmwarePluginLog) << "USVPX4FirmwarePlugin created";
}

USVPX4FirmwarePlugin::~USVPX4FirmwarePlugin()
{
}

QString USVPX4FirmwarePlugin::vehicleImageOpaque(const Vehicle *vehicle) const
{
    Q_UNUSED(vehicle)
    return QStringLiteral("/qmlimages/Boat.svg");
}

QString USVPX4FirmwarePlugin::vehicleImageOutline(const Vehicle *vehicle) const
{
    Q_UNUSED(vehicle)
    return QStringLiteral("/qmlimages/Boat.svg");
}

QString USVPX4FirmwarePlugin::brandImageIndoor(const Vehicle *vehicle) const
{
    Q_UNUSED(vehicle)
    return QStringLiteral("/custom/img/usv-logo-white.png");
}

QString USVPX4FirmwarePlugin::brandImageOutdoor(const Vehicle *vehicle) const
{
    Q_UNUSED(vehicle)
    return QStringLiteral("/custom/img/usv-logo-black.png");
}

QMap<QString, FactGroup*>* USVPX4FirmwarePlugin::factGroups()
{
    _nameToFactGroupMap["usvPayload"] = new USVPayloadFactGroup(this);
    return &_nameToFactGroupMap;
}

void USVPX4FirmwarePlugin::initializeVehicle(Vehicle *vehicle)
{
    PX4FirmwarePlugin::initializeVehicle(vehicle);
    if (auto *payload = qobject_cast<USVPayloadFactGroup*>(vehicle->getFactGroup(QStringLiteral("usvPayload")))) {
        payload->setParent(vehicle);
        payload->setVehicleId(vehicle->id());
    }
}
