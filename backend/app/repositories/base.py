from typing import Any, Dict, Generic, List, Optional, Type, TypeVar, Union
from uuid import UUID
from datetime import datetime, timezone
from sqlalchemy import select, update, and_, func
from sqlalchemy.orm import Session
from backend.app.models.base import Base

ModelType = TypeVar("ModelType", bound=Base)

class BaseRepository(Generic[ModelType]):
    """Generic repository layer implementing basic CRUD, filtering, pagination, and sorting."""

    def __init__(self, model: Type[ModelType]):
        self.model = model

    def _coerce_field(self, field_name: str, value: Any) -> Any:
        """Coerces value to UUID if the column type in the SQLAlchemy model is a UUID."""
        if value is None:
            return None
        try:
            column = self.model.__table__.columns.get(field_name)
            if column is not None:
                python_type = getattr(column.type, "python_type", None)
                if python_type is UUID:
                    if isinstance(value, str):
                        return UUID(value)
                    return value
        except Exception:
            pass
        return value

    def get(self, db: Session, id: Union[UUID, str]) -> Optional[ModelType]:
        """Loads a record by primary key, excluding soft-deleted records if applicable."""
        id_clean = self._coerce_field("id", id)
        filters = [self.model.id == id_clean]
        if hasattr(self.model, "is_deleted"):
            filters.append(self.model.is_deleted == False)
        
        stmt = select(self.model).where(and_(*filters))
        return db.execute(stmt).scalar_one_or_none()

    def get_multi(
        self,
        db: Session,
        *,
        skip: int = 0,
        limit: int = 100,
        filters: Optional[Dict[str, Any]] = None,
        sort_by: Optional[str] = None,
        sort_desc: bool = False,
        search_query: Optional[str] = None,
        search_fields: Optional[List[str]] = None
    ) -> List[ModelType]:
        """Queries multiple records with filtering, sorting, pagination, and search support."""
        query_filters = []
        
        # Automatic soft-delete exclusion
        if hasattr(self.model, "is_deleted"):
            query_filters.append(self.model.is_deleted == False)

        # Apply specific field column filters
        if filters:
            for field, val in filters.items():
                if hasattr(self.model, field) and val is not None:
                    val_clean = self._coerce_field(field, val)
                    query_filters.append(getattr(self.model, field) == val_clean)

        # Apply basic search query text match
        if search_query and search_fields:
            search_filters = []
            for field in search_fields:
                if hasattr(self.model, field):
                    search_filters.append(
                        getattr(self.model, field).ilike(f"%{search_query}%")
                    )
            if search_filters:
                from sqlalchemy import or_
                query_filters.append(or_(*search_filters))

        stmt = select(self.model).where(and_(*query_filters))

        # Apply sorting
        if sort_by and hasattr(self.model, sort_by):
            sort_attr = getattr(self.model, sort_by)
            if sort_desc:
                stmt = stmt.order_by(sort_attr.desc())
            else:
                stmt = stmt.order_by(sort_attr.asc())
        elif hasattr(self.model, "created_at"):
            stmt = stmt.order_by(getattr(self.model, "created_at").desc())

        # Apply offset pagination
        stmt = stmt.offset(skip).limit(limit)
        return list(db.execute(stmt).scalars().all())

    def count(self, db: Session, *, filters: Optional[Dict[str, Any]] = None) -> int:
        """Returns total record count matching filters, excluding soft-deleted records."""
        query_filters = []
        if hasattr(self.model, "is_deleted"):
            query_filters.append(self.model.is_deleted == False)

        if filters:
            for field, val in filters.items():
                if hasattr(self.model, field) and val is not None:
                    val_clean = self._coerce_field(field, val)
                    query_filters.append(getattr(self.model, field) == val_clean)

        stmt = select(func.count()).select_from(self.model).where(and_(*query_filters))
        return db.execute(stmt).scalar() or 0

    def create(self, db: Session, *, obj_in: Dict[str, Any]) -> ModelType:
        """Creates a record from dictionary inputs, resolving relationships."""
        clean_in = {}
        for k, v in obj_in.items():
            clean_in[k] = self._coerce_field(k, v)
                
        db_obj = self.model(**clean_in)
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj

    def update(
        self,
        db: Session,
        *,
        db_obj: ModelType,
        obj_in: Union[Dict[str, Any], Any]
    ) -> ModelType:
        """Updates an existing database record, updating updated_at if present."""
        if isinstance(obj_in, dict):
            update_data = obj_in
        else:
            update_data = obj_in.dict(exclude_unset=True)

        for field in update_data:
            if hasattr(db_obj, field):
                val = self._coerce_field(field, update_data[field])
                setattr(db_obj, field, val)

        if hasattr(db_obj, "updated_at"):
            setattr(db_obj, "updated_at", datetime.now(timezone.utc))

        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj

    def remove(self, db: Session, *, id: Union[UUID, str]) -> Optional[ModelType]:
        """Loads and deletes a record physically from the database."""
        id_clean = self._coerce_field("id", id)
        obj = db.get(self.model, id_clean)
        if obj:
            db.delete(obj)
            db.commit()
        return obj

    def soft_delete(self, db: Session, *, id: Union[UUID, str]) -> Optional[ModelType]:
        """Applies a soft-delete to a record if it supports it, marking it deleted."""
        id_clean = self._coerce_field("id", id)
        obj = db.get(self.model, id_clean)
        if obj and hasattr(obj, "is_deleted"):
            setattr(obj, "is_deleted", True)
            if hasattr(obj, "deleted_at"):
                setattr(obj, "deleted_at", datetime.now(timezone.utc))
            db.add(obj)
            db.commit()
            db.refresh(obj)
        return obj
