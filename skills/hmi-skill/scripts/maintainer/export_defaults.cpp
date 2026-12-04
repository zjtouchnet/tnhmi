// Maintenance snapshot only: use the real defaults, not a reimplementation.
#include "editor/WidgetDefaults.h"
#include "editor/bcg_chart_gauge/BCGChartGaugeCatalog.h"
#include "tn_draw_pipe.h"
#include <QCryptographicHash>
#include <QGuiApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMetaType>
#include <QSet>
#include <QStringList>
#include <QVariant>

#include <array>

namespace {

QString variantJsonType(const QVariant &value)
{
    const int typeId = value.metaType().id();
    switch (typeId) {
    case QMetaType::Bool:
        return QStringLiteral("boolean");
    case QMetaType::Char:
    case QMetaType::SChar:
    case QMetaType::UChar:
    case QMetaType::Short:
    case QMetaType::UShort:
    case QMetaType::Int:
    case QMetaType::UInt:
    case QMetaType::Long:
    case QMetaType::ULong:
    case QMetaType::LongLong:
    case QMetaType::ULongLong:
        return QStringLiteral("integer");
    case QMetaType::Float:
    case QMetaType::Double:
        return QStringLiteral("number");
    case QMetaType::QString:
    case QMetaType::QByteArray:
        return QStringLiteral("string");
    case QMetaType::QStringList:
    case QMetaType::QVariantList:
        return QStringLiteral("array");
    case QMetaType::QVariantMap:
    case QMetaType::QVariantHash:
        return QStringLiteral("object");
    case QMetaType::UnknownType:
    case QMetaType::Nullptr:
        return QStringLiteral("null");
    default:
        break;
    }

    const QJsonValue jsonValue = QJsonValue::fromVariant(value);
    switch (jsonValue.type()) {
    case QJsonValue::Null:
    case QJsonValue::Undefined:
        return QStringLiteral("null");
    case QJsonValue::Bool:
        return QStringLiteral("boolean");
    case QJsonValue::Double:
        return QStringLiteral("number");
    case QJsonValue::String:
        return QStringLiteral("string");
    case QJsonValue::Array:
        return QStringLiteral("array");
    case QJsonValue::Object:
        return QStringLiteral("object");
    }
    return QStringLiteral("null");
}

void appendDefaultPropertyTypes(QJsonArray *types,
                                const QVariant &value,
                                const QJsonArray &path)
{
    const char *metaTypeName = value.metaType().name();
    QJsonObject record{{QStringLiteral("pathComponents"), path},
                       {QStringLiteral("type"), variantJsonType(value)},
                       {QStringLiteral("qtType"), metaTypeName
                            ? QString::fromLatin1(metaTypeName)
                            : QStringLiteral("unknown")}};
    types->append(record);

    if (value.metaType().id() == QMetaType::QVariantMap) {
        const QVariantMap values = value.toMap();
        for (auto it = values.cbegin(); it != values.cend(); ++it) {
            QJsonArray childPath = path;
            childPath.append(it.key());
            appendDefaultPropertyTypes(types, it.value(), childPath);
        }
    } else if (value.metaType().id() == QMetaType::QVariantHash) {
        const QVariantHash values = value.toHash();
        QStringList keys = values.keys();
        keys.sort();
        for (const QString &key : keys) {
            QJsonArray childPath = path;
            childPath.append(key);
            appendDefaultPropertyTypes(types, values.value(key), childPath);
        }
    } else if (value.metaType().id() == QMetaType::QVariantList) {
        const QVariantList values = value.toList();
        for (qsizetype i = 0; i < values.size(); ++i) {
            QJsonArray childPath = path;
            childPath.append(static_cast<int>(i));
            appendDefaultPropertyTypes(types, values.at(i), childPath);
        }
    } else if (value.metaType().id() == QMetaType::QStringList) {
        const QStringList values = value.toStringList();
        for (qsizetype i = 0; i < values.size(); ++i) {
            QJsonArray childPath = path;
            childPath.append(static_cast<int>(i));
            appendDefaultPropertyTypes(types, values.at(i), childPath);
        }
    }
}

QString endpointDirectionName(TnDrawPipeEndpointDirection direction)
{
    switch (direction) {
    case TnDrawPipeEndpointDirection::Left: return QStringLiteral("left");
    case TnDrawPipeEndpointDirection::Right: return QStringLiteral("right");
    case TnDrawPipeEndpointDirection::Up: return QStringLiteral("up");
    case TnDrawPipeEndpointDirection::Down: return QStringLiteral("down");
    case TnDrawPipeEndpointDirection::Custom: return QStringLiteral("custom");
    case TnDrawPipeEndpointDirection::None: return QStringLiteral("none");
    }
    return QStringLiteral("none");
}

bool readSource(const QString &path, QByteArray *contents)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly))
        return false;
    *contents = file.readAll();
    return !contents->isEmpty();
}

bool writePipeEndpointMetadata(const QString &outputPath,
                               const QString &headerPath,
                               const QString &implementationPath)
{
    QByteArray headerBytes;
    QByteArray implementationBytes;
    if (!readSource(headerPath, &headerBytes)
        || !readSource(implementationPath, &implementationBytes)) {
        return false;
    }

    const QByteArray combinedSource = headerBytes + '\0' + implementationBytes;
    const QJsonObject sources{
        {QStringLiteral("tn_draw_pipe.h"), QString::fromLatin1(
             QCryptographicHash::hash(headerBytes, QCryptographicHash::Sha256).toHex())},
        {QStringLiteral("tn_draw_pipe.cpp"), QString::fromLatin1(
             QCryptographicHash::hash(implementationBytes, QCryptographicHash::Sha256).toHex())}
    };
    const std::array<TnDrawPipeMainType, 11> pipeTypes{{
        TnDrawPipeMainType::Straight,
        TnDrawPipeMainType::ElbowEast,
        TnDrawPipeMainType::Tee,
        TnDrawPipeMainType::Cross,
        TnDrawPipeMainType::FourCornerBypass,
        TnDrawPipeMainType::StraightCoupling,
        TnDrawPipeMainType::MultiBendSpool,
        TnDrawPipeMainType::UShapeTray,
        TnDrawPipeMainType::ElbowSouth,
        TnDrawPipeMainType::ElbowWest,
        TnDrawPipeMainType::ElbowNorth
    }};

    QJsonArray rotations;
    rotations.append(QJsonObject{{QStringLiteral("key"), QStringLiteral("right")},
                                 {QStringLiteral("orientation"), int(TnDrawPipeOrientation::Right)}});
    rotations.append(QJsonObject{{QStringLiteral("key"), QStringLiteral("down")},
                                 {QStringLiteral("orientation"), int(TnDrawPipeOrientation::Down)}});
    rotations.append(QJsonObject{{QStringLiteral("key"), QStringLiteral("left")},
                                 {QStringLiteral("orientation"), int(TnDrawPipeOrientation::Left)}});
    rotations.append(QJsonObject{{QStringLiteral("key"), QStringLiteral("up")},
                                 {QStringLiteral("orientation"), int(TnDrawPipeOrientation::Up)}});

    QJsonArray pipeTypeRecords;
    for (TnDrawPipeMainType type : pipeTypes) {
        const TnDrawPipeTypeMetadata typeMetadata = tnDrawPipeTypeMetadata(type);
        const TnDrawPipeGeometryMetadata geometry = tnDrawPipeNormalizedGeometryMetadata(type);
        if (typeMetadata.key.isEmpty() || !geometry.normalized_space
            || geometry.endpoints.size() != typeMetadata.endpoint_count) {
            return false;
        }

        QJsonArray endpoints;
        for (const TnDrawPipeEndpointMetadata &endpoint : geometry.endpoints) {
            endpoints.append(QJsonObject{
                {QStringLiteral("index"), endpoint.index},
                {QStringLiteral("key"), endpoint.key},
                {QStringLiteral("anchor"), QJsonObject{
                     {QStringLiteral("x"), endpoint.anchor.x()},
                     {QStringLiteral("y"), endpoint.anchor.y()}}},
                {QStringLiteral("outwardVector"), QJsonObject{
                     {QStringLiteral("x"), endpoint.outward_vector.x()},
                     {QStringLiteral("y"), endpoint.outward_vector.y()}}},
                {QStringLiteral("direction"), endpointDirectionName(endpoint.direction)},
                {QStringLiteral("supportsAutoJoin"), endpoint.supports_auto_join}
            });
        }

        pipeTypeRecords.append(QJsonObject{
            {QStringLiteral("typeKey"), typeMetadata.key},
            {QStringLiteral("typeId"), typeMetadata.unique_id},
            {QStringLiteral("endpointCount"), typeMetadata.endpoint_count},
            {QStringLiteral("branchEndpointCount"), typeMetadata.branch_endpoint_count},
            {QStringLiteral("autoJoinSupported"), typeMetadata.auto_join.supported},
            {QStringLiteral("removed"), typeMetadata.key.endsWith(QStringLiteral("_removed"))},
            {QStringLiteral("endpoints"), endpoints}
        });
    }

    const QJsonObject root{
        {QStringLiteral("schemaVersion"), 1},
        {QStringLiteral("sourceSha256"), QString::fromLatin1(
             QCryptographicHash::hash(combinedSource, QCryptographicHash::Sha256).toHex())},
        {QStringLiteral("sources"), sources},
        {QStringLiteral("coordinateSpace"), QStringLiteral("normalized-template-default-properties")},
        {QStringLiteral("normalizedOnly"), true},
        {QStringLiteral("note"), QStringLiteral("Endpoints are normalized template metadata with default properties, not resolved or actual geometry; runtime properties, rect, and rotation may change coordinates/directions.")},
        {QStringLiteral("rotationKeys"), rotations},
        {QStringLiteral("pipeTypes"), pipeTypeRecords}
    };

    const QFileInfo outputInfo(outputPath);
    if (!QDir().mkpath(outputInfo.absolutePath()))
        return false;
    QFile output(outputPath);
    if (!output.open(QIODevice::WriteOnly | QIODevice::Truncate))
        return false;
    const QByteArray bytes = QJsonDocument(root).toJson(QJsonDocument::Indented);
    return output.write(bytes) == bytes.size();
}

} // namespace

int main(int argc, char **argv)
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    if (argc != 6) return 2;
    QFile input(QString::fromLocal8Bit(argv[1]));
    if (!input.open(QIODevice::ReadOnly)) return 3;
    auto catalog = QJsonDocument::fromJson(input.readAll()).object();
    QSet<QString> names;
    for (auto entry : catalog.value("types").toArray())
        names.insert(entry.toObject().value("widgetType").toString());
    for (auto entry : catalog.value("commands").toArray())
        names.insert(entry.toObject().value("commandKey").toString());
    QDir output(QString::fromLocal8Bit(argv[2]));
    if (!output.mkpath(".")) return 4;
    QStringList ordered = names.values();
    ordered.sort();
    for (const QString &name : ordered) {
        auto state = makeWidgetSchemaState(name);
        QString canonical = BCGChartGaugeCatalog::isKnownCommand(name)
            ? BCGChartGaugeCatalog::editorType(name) : name;
        QJsonObject root{{"requestedType", name}, {"widgetType", canonical},
            {"displayName", state.displayName},
            {"defaultProperties", QJsonObject::fromVariantMap(state.props)},
            {"defaultPropertyTypes", QJsonArray{}},
            {"defaultSize", QJsonObject{{"width", state.size.width()}, {"height", state.size.height()}}},
            {"supportsReadBinding", widgetSupportsReadBinding(canonical)},
            {"supportsWriteBinding", widgetSupportsWriteBinding(canonical)},
            {"supportsAction", widgetSupportsAction(canonical)},
            {"source", "src/editor/WidgetDefaults.cpp::makeWidgetSchemaState"},
            {"scope", "Exact source defaults; supplemental panel fields and constraints are documented separately."}};
        QJsonArray propertyTypes;
        QJsonArray propsPath;
        propsPath.append(QStringLiteral("props"));
        appendDefaultPropertyTypes(&propertyTypes, QVariant(state.props), propsPath);
        root.insert(QStringLiteral("defaultPropertyTypes"), propertyTypes);
        QFile file(output.filePath(name + ".json"));
        if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)) return 5;
        auto data = QJsonDocument(root).toJson(QJsonDocument::Indented);
        if (file.write(data) != data.size()) return 6;
    }
    return writePipeEndpointMetadata(QString::fromLocal8Bit(argv[3]),
                                     QString::fromLocal8Bit(argv[4]),
                                     QString::fromLocal8Bit(argv[5])) ? 0 : 7;
}
